"""Local native dependency provisioning primitives (no UI or production pins).

A caller supplies an app-owned, existing private root and trusted pins.
A generation is usable only after its ready marker and all pinned executables
are checked. Never replace or delete an earlier generation, even if corrupt.
Concurrent installers may publish independent complete generations.
"""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import uuid
import zipfile

from spotdesk.dependency_archive import (
    _check_pin, _check_url, _copy_verified, download_verified,
)


@dataclass(frozen=True)
class Binary:
    member: str
    name: str
    size: int
    digest: str


@dataclass(frozen=True)
class Asset:
    url: str | None
    size: int
    digest: str
    binaries: tuple[Binary, ...]
    archive: Path | None = None


def _safe_member(name):
    return (isinstance(name, str) and bool(name) and "\\" not in name
            and ":" not in name and "\x00" not in name
            and all(part not in ("", ".", "..") for part in name.split("/")))


def _validate(assets, hosts):
    if not assets:
        raise ValueError("Empty dependency manifest")
    names = set()
    for asset in assets:
        _check_pin(asset.size, asset.digest)
        if asset.archive is None:
            _check_url(asset.url, hosts)
        elif (asset.url is not None or not isinstance(asset.archive, Path)
              or not asset.archive.is_absolute()):
            raise ValueError("Invalid pinned local archive")
        if not asset.binaries:
            raise ValueError("Asset without binaries")
        members = set()
        for binary in asset.binaries:
            _check_pin(binary.size, binary.digest)
            if (not _safe_member(binary.member)
                    or binary.member.casefold() in members
                    or binary.name not in ("ffmpeg", "ffprobe", "deno",
                                           "ffmpeg.exe", "ffprobe.exe", "deno.exe")
                    or binary.name.casefold() in names
                    or binary.member.rsplit("/", 1)[-1] != binary.name):
                raise ValueError("Invalid or duplicate binary pin")
            members.add(binary.member.casefold())
            names.add(binary.name.casefold())
    if names not in ({"ffmpeg", "ffprobe", "deno"}, {"ffmpeg.exe", "ffprobe.exe", "deno.exe"}):
        raise ValueError("Incomplete native dependency manifest")


def _ordinary(path, *, directory):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (not valid or getattr(info, "st_file_attributes", 0) & 0x400
            or (not directory and info.st_nlink != 1)):
        raise ValueError("Unexpected dependency filesystem entry")
    return info


def _identity(info):
    return info.st_dev, info.st_ino


def _check_root(root, identity):
    if _identity(_ordinary(root, directory=True)) != identity:
        raise ValueError("Dependency root changed")


def _verify_file(path, size, digest, cancelled):
    before = _ordinary(path, directory=False)
    if before.st_size != size:
        raise ValueError("Unexpected binary size")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if _identity(opened) != _identity(before) or not stat.S_ISREG(opened.st_mode):
            raise ValueError("Dependency replaced before verification")
        _copy_verified(stream, None, size, digest, cancelled=cancelled)
        after = _ordinary(path, directory=False)
        if (_identity(after), after.st_size, after.st_mtime_ns) != (
                _identity(before), before.st_size, before.st_mtime_ns):
            raise ValueError("Dependency changed during verification")


def _extract(asset, archive, directory, cancelled):
    # The archive has a trusted compressed hash. Even then, never extract
    # paths from ZIP entries and reject ambiguous or unsafe metadata.
    with archive.open("rb") as stream:
        _copy_verified(stream, None, asset.size, asset.digest, cancelled=cancelled)
        stream.seek(0)
        with zipfile.ZipFile(stream) as zipped:
            entries = zipped.infolist()
            if len(entries) > 10000:
                raise ValueError("Too many archive members")
            seen = set()
            for entry in entries:
                name = entry.orig_filename.rstrip("/")
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if (not _safe_member(name) or name.casefold() in seen
                        or mode not in (0, stat.S_IFREG, stat.S_IFDIR)
                        or entry.external_attr & 0x400 or entry.flag_bits & 1):
                    raise ValueError("Unsafe archive member")
                seen.add(name.casefold())
            for binary in asset.binaries:
                entry = zipped.getinfo(binary.member)
                if (entry.is_dir() or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                        or entry.external_attr & 0x10 or entry.file_size != binary.size):
                    raise ValueError("Unexpected executable member")
                path = directory / binary.name
                with zipped.open(entry) as source, path.open("xb") as target:
                    _copy_verified(source, target, binary.size, binary.digest, cancelled=cancelled)
                    target.flush()
                    os.fsync(target.fileno())
                if os.name != "nt":
                    path.chmod(0o700)


def _generation(root, identity, directory, assets, cancelled):
    _check_root(root, identity)
    before = _ordinary(directory, directory=True)
    expected = {binary.name for asset in assets for binary in asset.binaries}
    if {entry.name for entry in directory.iterdir()} != expected | {".ready"}:
        raise ValueError("Unexpected generation contents")
    marker = _ordinary(directory / ".ready", directory=False)
    if marker.st_size:
        raise ValueError("Invalid ready marker")
    for asset in assets:
        for binary in asset.binaries:
            path = directory / binary.name
            _verify_file(path, binary.size, binary.digest, cancelled)
            if os.name != "nt" and not os.access(path, os.X_OK):
                raise ValueError("Dependency is not executable")
    _check_root(root, identity)
    if _identity(_ordinary(directory, directory=True)) != _identity(before):
        raise ValueError("Dependency generation changed")
    return directory


def _inputs(root, version, assets, hosts):
    if not isinstance(version, str) or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,80}", version):
        raise ValueError("Invalid dependency generation version")
    _validate(assets, hosts)
    root = Path(root)
    if not root.is_absolute():
        raise ValueError("Dependency root must be absolute")
    # Reject a symlink/reparse point at the root itself; canonicalize ordinary
    # OS parent aliases (e.g. /var on macOS) once at this trust boundary.
    original = _ordinary(root, directory=True)
    root = root.resolve(strict=True)
    identity = _identity(original)
    _check_root(root, identity)
    return root, identity


def _find(root, identity, version, assets, cancelled):
    pattern = re.compile(re.escape(version) + r"-[a-f0-9]{32}")
    for directory in sorted(root.iterdir()):
        if cancelled():
            raise InterruptedError("Dependency verification cancelled")
        if not pattern.fullmatch(directory.name):
            continue
        try:
            return _generation(root, identity, directory, assets, cancelled)
        except InterruptedError:
            raise
        except (OSError, ValueError):
            # Leave corrupt, incomplete or unexpected directories untouched.
            continue
    return None


def find_installed(root, version, assets, hosts, *, cancelled=lambda: False):
    """Return a fully rehashed generation or None. Never trust a marker alone."""
    root, identity = _inputs(root, version, assets, hosts)
    return _find(root, identity, version, assets, cancelled)


def install(root, version, assets, hosts, *, cancelled=lambda: False,
            progress=lambda received, total: None):
    """Install verified binaries into a new generation; marker is commit point.

    The root must be private to the application, not an arbitrary music path.
    Incomplete generations are intentionally preserved on interruption/crash;
    they are never selected and cannot overwrite a completed generation.
    """
    root, identity = _inputs(root, version, assets, hosts)
    existing = _find(root, identity, version, assets, cancelled)
    if existing is not None:
        return existing
    if cancelled():
        raise InterruptedError("Dependency installation cancelled")
    directory = root / (version + "-" + uuid.uuid4().hex)
    directory.mkdir(mode=0o700)
    generation_identity = _identity(_ordinary(directory, directory=True))
    total = sum(asset.size for asset in assets)
    received = 0
    for asset in assets:
        _check_root(root, identity)
        if _identity(_ordinary(directory, directory=True)) != generation_identity:
            raise ValueError("Dependency generation changed")
        archive = directory / "download.zip"
        if asset.archive is None:
            download_verified(asset.url, archive, size=asset.size, digest=asset.digest,
                              hosts=hosts, cancelled=cancelled,
                              progress=lambda count: progress(received + count, total))
        else:
            before = _ordinary(asset.archive, directory=False)
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
            with os.fdopen(os.open(asset.archive, flags), "rb") as source:
                opened = os.fstat(source.fileno())
                if (not stat.S_ISREG(opened.st_mode) or _identity(opened) != _identity(before)
                        or opened.st_size != asset.size):
                    raise ValueError("Local archive changed")
                with archive.open("xb") as target:
                    _copy_verified(source, target, asset.size, asset.digest,
                                   cancelled=cancelled,
                                   progress=lambda count: progress(received + count, total))
        _extract(asset, archive, directory, cancelled)
        archive.unlink()
        received += asset.size
    _check_root(root, identity)
    if _identity(_ordinary(directory, directory=True)) != generation_identity:
        raise ValueError("Dependency generation changed")
    for asset in assets:
        for binary in asset.binaries:
            _verify_file(directory / binary.name, binary.size, binary.digest, cancelled)
    if cancelled():
        raise InterruptedError("Dependency installation cancelled")
    # Exclusive empty marker is visible only after all files have been flushed.
    # A power failure cannot turn corrupted bytes into a valid generation:
    # discovery always rehashes the complete pinned set.
    with (directory / ".ready").open("xb") as marker:
        os.fsync(marker.fileno())
    return _generation(root, identity, directory, assets, lambda: False)
