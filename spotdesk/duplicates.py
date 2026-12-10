"""Conservative, read-only verification of an existing planned audio file.

Run off the GUI thread: decoding reads the entire file. A matching editable
Spotify tag and duration are evidence of identity, not proof of audio matching.
"""
import os
from pathlib import Path, PureWindowsPath
import stat
import subprocess
import unicodedata

from mutagen import MutagenError
from spotdesk.audio import DEMUXERS, audio_suffix, read_audio, source_url

from spotdesk.links import normalize_spotify_link
from spotdesk.publication import _file_snapshot


def _ordinary(info, directory):
    return (not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)))


def _identity(info):
    return info.st_dev, info.st_ino


def _same_open_file(path_snapshot, handle_snapshot):
    # Windows path and handle stat APIs may report different ctime values
    # for the same newly tagged file. Compare ctime only within each API.
    if os.name == "nt":
        return path_snapshot[:-1] == handle_snapshot[:-1]
    return path_snapshot == handle_snapshot


def _nfc(name):
    return unicodedata.normalize("NFC", name)


def _decode_seconds(stream, ffmpeg, audio_format="mp3"):
    stream.seek(0)
    result = subprocess.run(
        [str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
         "-err_detect", "explode", "-progress", "pipe:1", "-nostats",
         "-protocol_whitelist", "pipe", "-f", DEMUXERS[audio_format], "-i", "pipe:0",
         "-map", "0:a:0", "-f", "null", "-"],
        stdin=stream, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=60, check=True,
    )
    lines = result.stdout.splitlines()
    if not lines or lines[-1] != b"progress=end":
        raise ValueError("Incomplete decode")
    times = [int(line.partition(b"=")[2]) for line in lines
             if line.startswith(b"out_time_us=") and line != b"out_time_us=N/A"]
    return times[-1] / 1_000_000 if times else 0


def inspect_existing_audio(root, relative, track, ffmpeg, *, audio_format):
    """Return (actual path, path-stat snapshot), or None (unverified).

    Call only for a planned existing-path conflict. Do not follow links or
    accept ambiguous/case-only spellings. No mutation, even when verification
    fails. Recheck snapshots; this is not a sandbox against concurrent hostile
    changes by the same account. Reverify at the point of skipping.
    """
    try:
        relative = Path(relative)
        if (relative.anchor or PureWindowsPath(str(relative)).anchor
                or relative.suffix != audio_suffix(audio_format) or not relative.parts
                or any(p in {".", ".."} or "\\" in p or ":" in p for p in relative.parts)):
            return None
        expected = normalize_spotify_link(track.get("url") or "")
        duration = track.get("duration")
        if "/track/" not in expected or type(duration) is not int or duration <= 0 or not ffmpeg:
            return None
        tolerance = min(1.25, duration * 0.1)
        root = Path(root).resolve(strict=True)
        parent = root
        chain = []
        for name in relative.parts:
            info = parent.lstat()
            if not _ordinary(info, True):
                return None
            chain.append((parent, _identity(info)))
            matches = [p for p in parent.iterdir() if _nfc(p.name.casefold()) == _nfc(name.casefold())]
            if len(matches) != 1 or _nfc(matches[0].name) != _nfc(name):
                return None
            parent = matches[0]
        path = parent
        before = path.lstat()
        if not _ordinary(before, False) or before.st_size <= 0 or before.st_nlink != 1:
            return None
        snapshot = _file_snapshot(before)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb", buffering=0) as stream:
            opened = os.fstat(stream.fileno())
            handle_snapshot = _file_snapshot(opened)
            if not _ordinary(opened, False) or not _same_open_file(snapshot, handle_snapshot):
                return None
            audio = read_audio(stream, audio_format)
            if (normalize_spotify_link(source_url(audio, audio_format)) != expected
                    or not abs(audio.info.length - duration) <= tolerance):
                return None
            decoded = _decode_seconds(stream, ffmpeg, audio_format)
            if decoded <= 0 or not abs(decoded - duration) <= tolerance:
                return None
            if _file_snapshot(os.fstat(stream.fileno())) != handle_snapshot:
                return None
        if root.resolve(strict=True) != root:
            return None
        for folder, identity in chain:
            current = folder.lstat()
            if not _ordinary(current, True) or _identity(current) != identity:
                return None
        current = path.lstat()
        if not _ordinary(current, False) or _file_snapshot(current) != snapshot:
            return None
        return path, snapshot
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError, MutagenError, subprocess.SubprocessError):
        return None


def inspect_existing_mp3(root, relative, track, ffmpeg):
    return inspect_existing_audio(root, relative, track, ffmpeg, audio_format="mp3")


def verified_existing_audio(root, relative, track, ffmpeg, *, audio_format):
    result = inspect_existing_audio(root, relative, track, ffmpeg, audio_format=audio_format)
    return result[0] if result is not None else None


def verified_existing_mp3(root, relative, track, ffmpeg):
    return verified_existing_audio(root, relative, track, ffmpeg, audio_format="mp3")


def unchanged_existing_audio(root, relative, snapshot, *, audio_format):
    """Recheck a worker-verified path without decoding or following redirects.

    Root identity is the caller's responsibility. The result is a snapshot,
    not a lock or authorization to skip a future operation.
    """
    try:
        relative = Path(relative)
        if (relative.anchor or PureWindowsPath(str(relative)).anchor
                or relative.suffix != audio_suffix(audio_format) or not relative.parts
                or any(p in {".", ".."} or "\\" in p or ":" in p for p in relative.parts)
                or not isinstance(snapshot, (list, tuple)) or len(snapshot) != 6
                or any(type(value) is not int for value in snapshot)):
            return False
        path = Path(root)
        for part in relative.parts:
            if not _ordinary(path.lstat(), True):
                return False
            path /= part
        info = path.lstat()
        return (_ordinary(info, False) and info.st_nlink == 1
                and _file_snapshot(info) == tuple(snapshot))
    except (OSError, ValueError, TypeError, RuntimeError):
        return False


def unchanged_existing_mp3(root, relative, snapshot):
    return unchanged_existing_audio(root, relative, snapshot, audio_format="mp3")
