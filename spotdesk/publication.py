"""Development publication primitive for a verified, isolated probe result.

The caller must wait for successful worker exit and keep the destination stable.
No copy fallback: unsupported filesystems leave the verified result in its job.
"""
from dataclasses import dataclass
import os
from pathlib import Path, PureWindowsPath
import stat
import unicodedata


def _ordinary(path, *, directory):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise ValueError("Redirected or unexpected filesystem entry")
    return info


def _key(name):
    return unicodedata.normalize("NFC", name.casefold())


@dataclass(frozen=True)
class Destination:
    root: Path
    identity: tuple[int, int]

    @classmethod
    def capture(cls, root):
        root = Path(root).resolve(strict=True)
        info = _ordinary(root, directory=True)
        return cls(root, (info.st_dev, info.st_ino))

    def check(self):
        info = _ordinary(self.root, directory=True)
        if self.root.resolve(strict=True) != self.root or (info.st_dev, info.st_ino) != self.identity:
            raise ValueError("Destination changed after confirmation")


def _relative(value):
    # Require the same portable component rules as the planner, even for direct callers.
    from spotdesk.paths import _component

    path = Path(value)
    if (path.is_absolute() or path.anchor or PureWindowsPath(str(path)).anchor
            or not path.parts or path.suffix != ".mp3"
            or any(part in {".", ".."} or _component(part, "") != part
                   or len(part.encode("utf-8")) > 255 for part in path.parts)):
        raise ValueError("Invalid planned destination")
    return path


def _matches(parent, name):
    return [entry for entry in parent.iterdir() if _key(entry.name) == _key(name)]


def _target(destination, relative, *, create):
    destination.check()
    parent = destination.root
    for index, name in enumerate(relative.parts[:-1]):
        matches = _matches(parent, name)
        if matches:
            if len(matches) != 1 or unicodedata.normalize("NFC", matches[0].name) != name:
                raise FileExistsError("Conflicting directory name")
            child = matches[0]
        else:
            child = parent / name
            if create:
                child.mkdir()  # No exist_ok: a concurrent creation must be rechecked.
            else:
                return parent.joinpath(*relative.parts[index:])
        info = _ordinary(child, directory=True)
        if info.st_dev != destination.identity[0] or not child.resolve(strict=True).is_relative_to(destination.root):
            raise ValueError("Directory leaves the destination filesystem")
        parent = child
    if _matches(parent, relative.name):
        raise FileExistsError("Destination already exists")
    return parent / relative.name


def publish_verified(destination, relative, job, reported_path):
    """Publish an already verified MP3 without replacing an existing entry.

    Returns (final_path, retained_source). On Unix a hard link is created before
    removing the job's source; a cleanup failure never invalidates publication.
    This primitive is not yet a defense against concurrent hostile directory swaps.
    """
    relative = _relative(relative)
    destination.check()
    root = destination.root
    full = root / relative
    if len(str(full).encode("utf-16-le")) // 2 > 240 or len(str(full).encode("utf-8")) > 1023:
        raise ValueError("Destination path is too long")
    job = Path(job)
    if job.parent != root or not job.name.startswith("spotdesk-probe-"):
        raise ValueError("Unexpected job directory")
    _ordinary(job, directory=True)
    if job.resolve(strict=True) != job:
        raise ValueError("Redirected job directory")
    source = job / "result.mp3"
    if Path(reported_path) != source:
        raise ValueError("Unexpected worker result")
    info = _ordinary(source, directory=False)
    if info.st_size <= 0 or info.st_dev != destination.identity[0]:
        raise ValueError("Invalid verified result")
    # Preflight without writes, then repeat when creating the hierarchy.
    _target(destination, relative, create=False)
    _target(destination, relative, create=True)
    # A target that appeared while downloading/creating folders must not be replaced.
    target = _target(destination, relative, create=False)
    if os.name == "nt":
        os.rename(source, target)  # Windows rename fails if the target exists.
        return target, False
    os.link(source, target, follow_symlinks=False)
    try:
        source.unlink()
    except OSError:
        return target, True
    return target, False
