"""Publish an already verified isolated result, only after successful worker exit.

No copy fallback. Directory guards prevent following a replacement symlink at
commit; hostile same-account renames of open Unix directories are not prevented.
"""
from contextlib import ExitStack
from dataclasses import dataclass
import os
from pathlib import Path, PureWindowsPath
import stat
import sys
import unicodedata


def _ordinary(info, *, directory):
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise ValueError("Redirected or unexpected filesystem entry")
    return info


def _identity(info):
    return info.st_dev, info.st_ino


def _file_snapshot(info):
    return (*_identity(info), info.st_size, info.st_mtime_ns, info.st_nlink, info.st_ctime_ns)


def _valid_stat_tuple(value, length):
    return (isinstance(value, (tuple, list)) and len(value) == length
            and all(type(item) is int for item in value))


def _key(name):
    return unicodedata.normalize("NFC", name.casefold())


@dataclass(frozen=True)
class Destination:
    root: Path
    identity: tuple[int, int]

    @classmethod
    def capture(cls, root):
        root = Path(root).resolve(strict=True)
        return cls(root, _identity(_ordinary(root.lstat(), directory=True)))

    def check(self):
        info = _ordinary(self.root.lstat(), directory=True)
        if self.root.resolve(strict=True) != self.root or _identity(info) != self.identity:
            raise ValueError("Destination changed after confirmation")


def _relative(value, suffix=".mp3"):
    from spotdesk.paths import _component

    path = Path(value)
    if (path.is_absolute() or path.anchor or PureWindowsPath(str(path)).anchor
            or not path.parts or path.suffix != suffix
            or any(part in {".", ".."} or _component(part, "") != part
                   or len(part.encode("utf-8")) > 255 for part in path.parts)):
        raise ValueError("Invalid planned destination")
    return path


def _matches(names, name):
    return [entry for entry in names if _key(entry) == _key(name)]


def _directory_name(names, name):
    matches = _matches(names, name)
    if matches and (len(matches) != 1 or unicodedata.normalize("NFC", matches[0]) != name):
        raise FileExistsError("Conflicting directory name")
    return matches[0] if matches else None


def create_child_directory(destination, name):
    """Exclusively create one ordinary directory in a confirmed destination."""
    from spotdesk.paths import _component

    if (not name or name in {".", ".."} or _component(name, "") != name
            or len(name.encode("utf-8")) > 255):
        raise ValueError("Invalid directory name")
    destination.check()
    child = destination.root / name
    if os.name == "nt":
        from spotdesk.windows_publication import hold_directory

        with ExitStack() as stack:
            for path in (*reversed(destination.root.parents), destination.root):
                stack.enter_context(hold_directory(path))
            destination.check()
            if _matches([p.name for p in destination.root.iterdir()], name):
                raise FileExistsError("Directory already exists")
            child.mkdir(mode=0o700)
            stack.enter_context(hold_directory(child))
            captured = Destination(child, _identity(_ordinary(child.lstat(), directory=True)))
            destination.check()
            captured.check()
            return captured
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(destination.root, flags)
    try:
        if _identity(_ordinary(os.fstat(fd), directory=True)) != destination.identity:
            raise ValueError("Destination changed after confirmation")
        destination.check()
        if _matches(os.listdir(fd), name):
            raise FileExistsError("Directory already exists")
        os.mkdir(name, mode=0o700, dir_fd=fd)
        info = _ordinary(os.stat(name, dir_fd=fd, follow_symlinks=False), directory=True)
        captured = Destination(child, _identity(info))
        destination.check()
        captured.check()
        if _matches(os.listdir(fd), name) != [name]:
            raise FileExistsError("Ambiguous directory")
        return captured
    finally:
        os.close(fd)


def cleanup_empty_workspace(destination, job, directories):
    """Best-effort Windows cleanup after the caller confirms publication.

    Only creation-time identities and the fixed workspace layouts are accepted.
    Unknown entries, nonempty children, missing evidence and redirects are
    retained. Never recursively enumerate or delete arbitrary paths. Unix
    descriptor guards do not lock directory names against replacement.
    """
    if os.name != "nt" or not isinstance(directories, dict):
        return False
    basic = {"home", "work", "temp"}
    upstream = basic | {"home/.spotdl", "home/.spotdl/temp"}
    if (set(directories) not in (set(), basic, upstream, upstream | {"temp/deno-cache"})
            or any(not _valid_stat_tuple(value, 2) for value in directories.values())
            or job.root.parent != destination.root
            or not job.root.name.startswith("spotdesk-probe-")):
        return False
    from spotdesk.windows_publication import hold_directory, remove_empty_directory

    try:
        children = {Path(name): Destination(job.root / name, tuple(identity))
                    for name, identity in directories.items()}
        # An explicit tree of captured directories; names outside these fixed
        # layouts cannot be authorized by the worker's completion event.
        children[Path(".")] = job
        ordered = sorted(children, key=lambda path: (len(path.parts), str(path)))

        def hold_checked(stack, captured):
            stack.enter_context(hold_directory(captured.root))
            captured.check()

        with ExitStack() as root_stack:
            for path in (*reversed(destination.root.parents), destination.root):
                root_stack.enter_context(hold_directory(path))
            destination.check()
            # Check every directory and its exact expected direct contents
            # while its captured ancestors are held. Nothing is removed if
            # an unknown entry is detected in this preflight.
            with ExitStack() as scan:
                for relative in ordered:
                    captured = children[relative]
                    hold_checked(scan, captured)
                    expected = {child.name for child in children
                                if child != relative and child.parent == relative}
                    if {entry.name for entry in captured.root.iterdir()} != expected:
                        return False
            # Delete leaves first. Reopen and verify each ancestor, and let
            # the native handle operation refuse a replaced/nonempty child.
            # A late change may leave part of the original empty tree intact.
            for relative in reversed(ordered):
                with ExitStack() as parents:
                    if relative != Path("."):
                        for ancestor in reversed(relative.parents):
                            hold_checked(parents, children[ancestor])
                    remove_empty_directory(children[relative])
            try:
                job.root.lstat()
            except FileNotFoundError:
                return True
    except (OSError, ValueError, RuntimeError):
        pass
    return False


def _check_source(info, destination):
    _ordinary(info, directory=False)
    if info.st_size <= 0 or info.st_dev != destination.identity[0] or info.st_nlink != 1:
        raise ValueError("Invalid verified result")


def _mac_rename(root_fd, source, target):
    import ctypes

    rename = ctypes.CDLL(None, use_errno=True).renameatx_np
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    # RENAME_EXCL | RENAME_NOFOLLOW_ANY; do not retry without either flag.
    if rename(root_fd, os.fsencode(source), root_fd, os.fsencode(target), 0x04 | 0x10):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def _unix_publish(destination, relative, job, source_name, snapshot):
    # Hold the root, job and each destination directory open; never follow a
    # symlink in an individual component. A descriptor is not a Unix rename lock.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        def open_dir(name, parent=None):
            _ordinary(os.stat(name, dir_fd=parent, follow_symlinks=False), directory=True)
            fd = os.open(name, flags, dir_fd=parent)
            stack.callback(os.close, fd)
            info = _ordinary(os.fstat(fd), directory=True)
            if info.st_dev != destination.identity[0]:
                raise ValueError("Directory leaves the destination filesystem")
            return fd

        root_fd = open_dir(destination.root)
        if _identity(os.fstat(root_fd)) != destination.identity:
            raise ValueError("Destination changed after confirmation")
        job_fd = open_dir(job.root.name, root_fd)
        if _identity(os.fstat(job_fd)) != job.identity:
            raise ValueError("Isolated job changed")
        chain = [(root_fd, job.root.name, job_fd)]
        source_info = os.stat(source_name, dir_fd=job_fd, follow_symlinks=False)
        _check_source(source_info, destination)
        if snapshot is not None and _file_snapshot(source_info) != snapshot:
            raise ValueError("Verified result changed")

        def check_chain():
            destination.check()
            for parent, name, child in chain:
                current = _ordinary(os.stat(name, dir_fd=parent, follow_symlinks=False), directory=True)
                if _identity(current) != _identity(os.fstat(child)):
                    raise ValueError("Directory changed during publication")

        parent_fd = root_fd
        parent_path = destination.root
        for name in relative.parts[:-1]:
            check_chain()
            actual = _directory_name(os.listdir(parent_fd), name)
            if actual is None:
                os.mkdir(name, dir_fd=parent_fd)
                actual = name
            child_fd = open_dir(actual, parent_fd)
            chain.append((parent_fd, actual, child_fd))
            parent_fd = child_fd
            parent_path /= actual
        check_chain()
        if _matches(os.listdir(parent_fd), relative.name):
            raise FileExistsError("Destination already exists")
        current = os.stat(source_name, dir_fd=job_fd, follow_symlinks=False)
        _check_source(current, destination)
        if _file_snapshot(current) != _file_snapshot(source_info):
            raise ValueError("Verified result changed")
        if sys.platform == "darwin":
            # Resolve both complete relative paths from the captured root in
            # the native no-follow rename, not from a possibly moved child fd.
            _mac_rename(root_fd, Path(job.root.name, source_name),
                        (parent_path / relative.name).relative_to(destination.root))
            check_chain()
            if _identity(os.stat(relative.name, dir_fd=parent_fd, follow_symlinks=False)) != _identity(source_info):
                raise ValueError("Published result changed")
            return parent_path / relative.name, False
        # Linux development tests only. Not a supported distribution target.
        os.link(source_name, relative.name, src_dir_fd=job_fd, dst_dir_fd=parent_fd,
                follow_symlinks=False)
        # Do not remove the job result if a directory or the source changed.
        # A renamed open directory may already contain the new link; report
        # failure rather than claiming success at a now unrelated path.
        check_chain()
        linked = os.stat(relative.name, dir_fd=parent_fd, follow_symlinks=False)
        if _identity(linked) != _identity(source_info):
            raise ValueError("Published result changed")
        try:
            if _identity(os.stat(source_name, dir_fd=job_fd, follow_symlinks=False)) != _identity(source_info):
                return parent_path / relative.name, True
            os.unlink(source_name, dir_fd=job_fd)
        except OSError:
            return parent_path / relative.name, True
        return parent_path / relative.name, False


def _windows_publish(destination, relative, job, source_name, snapshot):
    from spotdesk.windows_publication import hold_directory, rename_verified

    with ExitStack() as stack:
        # Pin ancestors as well: otherwise an intermediate directory could be
        # renamed and replaced even if the destination itself is held open.
        for path in (*reversed(destination.root.parents), destination.root):
            stack.enter_context(hold_directory(path))
        destination.check()
        _ordinary(job.root.lstat(), directory=True)
        stack.enter_context(hold_directory(job.root))
        job.check()
        source = job.root / source_name
        source_info = source.lstat()
        _check_source(source_info, destination)
        if snapshot is not None and _file_snapshot(source_info) != snapshot:
            raise ValueError("Verified result changed")
        parent = destination.root
        for name in relative.parts[:-1]:
            actual = _directory_name([entry.name for entry in parent.iterdir()], name)
            child = parent / (actual or name)
            if actual is None:
                child.mkdir()
            _ordinary(child.lstat(), directory=True)
            stack.enter_context(hold_directory(child))
            info = _ordinary(child.lstat(), directory=True)
            if info.st_dev != destination.identity[0]:
                raise ValueError("Directory leaves the destination filesystem")
            parent = child
        destination.check()
        if _matches([entry.name for entry in parent.iterdir()], relative.name):
            raise FileExistsError("Destination already exists")
        job.check()
        rename_verified(source, parent / relative.name, _identity(source_info),
                        _file_snapshot(source_info))
        return parent / relative.name, False


def stage_audio(job, work, snapshot, *, audio_format="mp3"):
    """Move the verified intermediate audio into its captured job, exclusively."""
    from spotdesk.audio import audio_suffix

    suffix = audio_suffix(audio_format)
    if work.root != job.root / "work" or not _valid_stat_tuple(snapshot, 6):
        raise ValueError("Invalid isolated workspace")
    job.check()
    work.check()
    relative = Path("result" + suffix)
    snapshot = tuple(snapshot)
    if os.name == "nt":
        final, retained = _windows_publish(job, relative, work, "audio" + suffix, snapshot)
    else:
        final, retained = _unix_publish(job, relative, work, "audio" + suffix, snapshot)
    if retained:
        raise OSError("Intermediate source retained")
    job.check()
    return final


def publish_verified(destination, relative, job, reported_path, *, snapshot=None, audio_format="mp3"):
    """Returns (final_path, retained_source); never replaces an existing entry.

    The job must belong to this operation. The caller must not invoke this on a
    cancelled/failed worker. Unsupported filesystems fail without a copy fallback.
    """
    from spotdesk.audio import audio_suffix

    return _publish(destination, relative, job, reported_path, audio_suffix(audio_format), snapshot)


def publish_playlist(destination, relative, job, reported_path, *, snapshot=None):
    """Publish a complete staged M3U8, never replace an existing file."""
    return _publish(destination, relative, job, reported_path, ".m3u8", snapshot)


def _publish(destination, relative, job, reported_path, suffix, snapshot):
    relative = _relative(relative, suffix)
    source_name = "result" + suffix
    destination.check()
    root = destination.root
    full = root / relative
    if len(str(full).encode("utf-16-le")) // 2 > 240 or len(str(full).encode("utf-8")) > 1023:
        raise ValueError("Destination path is too long")
    job_path = job.root if isinstance(job, Destination) else Path(job)
    if job_path.parent != root or not job_path.name.startswith("spotdesk-probe-"):
        raise ValueError("Unexpected job directory")
    if Path(reported_path) != job_path / source_name:
        raise ValueError("Unexpected worker result")
    if isinstance(job, Destination):
        if not _valid_stat_tuple(job.identity, 2) or not _valid_stat_tuple(snapshot, 6):
            raise ValueError("Missing job or verified file identity")
    else:
        # Low-level development fixtures may provide a path. Production
        # callers pass the captured identity and snapshot from the worker.
        job = Destination(job_path, _identity(_ordinary(job_path.lstat(), directory=True)))
    job.check()
    if snapshot is not None:
        if not _valid_stat_tuple(snapshot, 6):
            raise ValueError("Invalid verified file snapshot")
        snapshot = tuple(snapshot)
    if os.name == "nt":
        return _windows_publish(destination, relative, job, source_name, snapshot)
    return _unix_publish(destination, relative, job, source_name, snapshot)
