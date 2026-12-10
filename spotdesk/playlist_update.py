"""Read-only playlist update planning; no file changes or implicit library scan."""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from spotdesk.duplicates import verified_existing_mp3
from spotdesk.links import normalize_spotify_link
from spotdesk.paths import plan_paths


@dataclass(frozen=True)
class PlaylistEntry:
    url: str
    relative: Path
    state: str  # existing, missing, conflict
    conflict: str | None = None


def plan_playlist_update(root, tracks, ffmpeg, *, playlist_name, preset="auto",
                         previous_paths=None, **options):
    """Preserve input order, including repeated tracks.

    previous_paths maps canonical track URLs to previously associated relative
    paths. The caller must supply only records for the same playlist ID, root
    and layout settings, and a destination scope not shared with a different
    playlist. No discovery by title, folder name or global library.
    This snapshot is not a reservation: recheck before skipping or publishing.
    Run off the GUI thread because existing MP3s are decoded.
    """
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose an existing destination directory")
    previous_paths = previous_paths or {}
    tracks = list(tracks)
    urls = [normalize_spotify_link(track.get("url") or "") for track in tracks]
    if any("/track/" not in url for url in urls):
        raise ValueError("Expected track URLs")
    entries = [None] * len(tracks)
    pending = []
    for index, (track, url) in enumerate(zip(tracks, urls)):
        previous = previous_paths.get(url)
        verified = verified_existing_mp3(root, previous, track, ffmpeg) if previous is not None else None
        if verified is not None:
            entries[index] = PlaylistEntry(url, verified.relative_to(root), "existing")
        else:
            pending.append(index)
    plans = plan_paths(root, [tracks[i] for i in pending], "playlist", preset,
                       playlist_name=playlist_name, **options)
    for index, plan in zip(pending, plans):
        url = urls[index]
        if plan.conflict == "existing_path":
            verified = verified_existing_mp3(root, plan.relative, tracks[index], ffmpeg)
            if verified is not None:
                entries[index] = PlaylistEntry(url, verified.relative_to(root), "existing")
                continue
        state = "conflict" if plan.conflict else "missing"
        entries[index] = PlaylistEntry(url, plan.relative, state, plan.conflict)
    return entries


def render_m3u8(entries):
    """Render relative UTF-8 paths, for a playlist stored in the destination root.

    Caller must reverify the final ordered entries before exporting. This helper
    does not create, replace or delete any playlist or audio file.
    """
    lines = ["#EXTM3U"]
    for entry in entries:
        if entry.state != "existing":
            raise ValueError("Playlist contains unresolved tracks")
        path = entry.relative
        if (path.anchor or PureWindowsPath(str(path)).anchor or not path.parts
                or path.suffix != ".mp3"
                or any(part in {".", ".."} or "\\" in part or ":" in part
                       or any(ord(char) < 32 or ord(char) == 127 for char in part)
                       for part in path.parts)):
            raise ValueError("Invalid playlist path")
        # Prefix avoids interpreting a leading '#' as a playlist directive.
        lines.append("./" + path.as_posix())
    return ("\n".join(lines) + "\n").encode("utf-8")
