"""Read-only playlist update planning; no file changes or implicit library scan."""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import unicodedata

from spotdesk.audio import audio_suffix
from spotdesk.duplicates import verified_existing_audio
from spotdesk.links import normalize_spotify_link
from spotdesk.paths import _component, _key, _redirect, plan_paths


@dataclass(frozen=True)
class PlaylistEntry:
    url: str
    relative: Path
    state: str  # existing, missing, conflict
    conflict: str | None = None


def _valid_path(relative, *, audio_format="mp3"):
    path = Path(relative)
    return (not path.anchor and not PureWindowsPath(str(path)).anchor and bool(path.parts)
            and path.suffix == audio_suffix(audio_format)
            and not any(part in {".", ".."} or "\\" in part or ":" in part
                        or any(ord(char) < 32 or ord(char) == 127 for char in part)
                        for part in path.parts))


def _previous_absent(root, relative, *, audio_format="mp3"):
    """Distinguish a missing path from an unsafe, ambiguous or unreadable one."""
    try:
        if not _valid_path(relative, audio_format=audio_format):
            return False
        parent = root
        for name in Path(relative).parts:
            if _redirect(parent) or not parent.is_dir():
                return False
            matches = [p for p in parent.iterdir() if _key(p.name) == _key(name)]
            if not matches:
                return True
            if (len(matches) != 1 or _redirect(matches[0])
                    or unicodedata.normalize("NFC", matches[0].name)
                    != unicodedata.normalize("NFC", name)):
                return False
            parent = matches[0]
        return False
    except (OSError, ValueError, TypeError, RuntimeError):
        return False


def plan_playlist_update(root, tracks, ffmpeg, *, playlist_name, preset="auto",
                         previous_paths=None, scope_prefix=None, audio_format="mp3", **options):
    """Preserve input order, including repeated tracks.

    previous_paths maps canonical track URLs to previously associated relative
    paths. The caller must supply only records for the same playlist ID, root
    and layout settings, and a destination scope not shared with a different
    playlist. No discovery by title, folder name or global library.
    This snapshot is not a reservation: recheck before skipping or publishing.
    Run off the GUI thread because existing audio is decoded.
    """
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose an existing destination directory")
    audio_suffix(audio_format)
    previous_paths = previous_paths or {}
    if scope_prefix is not None:
        scope_prefix = Path(scope_prefix)
        if (scope_prefix.anchor or len(scope_prefix.parts) != 1
                or scope_prefix.name in {".", ".."}
                or _component(scope_prefix.name, "") != scope_prefix.name):
            raise ValueError("Invalid playlist scope")
        if any(not _valid_path(path, audio_format=audio_format) or Path(path).parts[0] != scope_prefix.name
               for path in previous_paths.values()):
            raise ValueError("Previous path outside playlist scope")
    tracks = list(tracks)
    urls = [normalize_spotify_link(track.get("url") or "") for track in tracks]
    if any("/track/" not in url for url in urls):
        raise ValueError("Expected track URLs")
    entries = [None] * len(tracks)
    pending = []
    for index, (track, url) in enumerate(zip(tracks, urls)):
        previous = previous_paths.get(url)
        verified = (verified_existing_audio(root, previous, track, ffmpeg, audio_format=audio_format)
                    if previous is not None else None)
        if verified is not None:
            entries[index] = PlaylistEntry(url, verified.relative_to(root), "existing")
        elif previous is not None and not _previous_absent(root, previous, audio_format=audio_format):
            entries[index] = PlaylistEntry(url, Path(previous), "conflict", "previous_unverified")
        else:
            pending.append(index)
    # A repeated missing track within the same playlist needs only one file.
    unique = {}
    for index in pending:
        unique.setdefault(urls[index], index)
    planned_indices = list(unique.values()) if scope_prefix is not None else pending
    plans = plan_paths(root, [tracks[i] for i in planned_indices], "playlist", preset,
                       playlist_name=playlist_name, scope_prefix=scope_prefix,
                       audio_format=audio_format, **options)
    for index, plan in zip(planned_indices, plans):
        url = urls[index]
        if plan.conflict == "existing_path" and scope_prefix is None:
            verified = verified_existing_audio(root, plan.relative, tracks[index], ffmpeg,
                                               audio_format=audio_format)
            if verified is not None:
                entries[index] = PlaylistEntry(url, verified.relative_to(root), "existing")
                continue
        state = "conflict" if plan.conflict else "missing"
        entries[index] = PlaylistEntry(url, plan.relative, state, plan.conflict)
    if scope_prefix is not None:
        for index in pending:
            first = unique[urls[index]]
            if index != first:
                entries[index] = entries[first]
    return entries


def render_m3u8(entries, *, audio_format="mp3"):
    """Render relative UTF-8 paths, for a playlist stored in the destination root.

    Caller must reverify the final ordered entries before exporting. This helper
    does not create, replace or delete any playlist or audio file.
    """
    lines = ["#EXTM3U"]
    for entry in entries:
        if entry.state != "existing":
            raise ValueError("Playlist contains unresolved tracks")
        path = entry.relative
        if not _valid_path(path, audio_format=audio_format):
            raise ValueError("Invalid playlist path")
        # Prefix avoids interpreting a leading '#' as a playlist directive.
        lines.append("./" + path.as_posix())
    return ("\n".join(lines) + "\n").encode("utf-8")
