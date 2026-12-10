"""Read-only planning of portable audio destinations; never publishes files."""
from dataclasses import dataclass
from pathlib import Path
import re
import stat
import unicodedata

from spotdesk.audio import audio_suffix


# (folder components, default filename)
_LAYOUTS = {
    "flat": ((), "artist-title"),
    "artist": (("artist",), "title"),
    "album": (("album",), "number-artist-title"),
    "artist-album": (("album_artist", "album"), "number-title"),
    "album-artist": (("album", "artist"), "title"),
    "playlist": (("playlist",), "number-artist-title"),
    "playlist-artist": (("playlist", "artist"), "title"),
    "playlist-album": (("playlist", "album"), "number-title"),
    "playlist-artist-album": (("playlist", "album_artist", "album"), "number-title"),
}
_AUTO = {"track": "flat", "album": "artist-album", "artist": "artist-album", "playlist": "playlist"}
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])", re.I)


def available_presets(source_kind):
    if source_kind not in _AUTO:
        raise ValueError("Unknown source kind")
    return ("auto", *(name for name in _LAYOUTS if source_kind == "playlist" or not name.startswith("playlist")))


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _component(value, fallback):
    value = unicodedata.normalize("NFC", _text(value))
    value = "".join("_" if ch in '<>:"/\\|?*' or unicodedata.category(ch) in {"Cc", "Cs"} else ch for ch in value)
    value = value.strip().rstrip(". ") or fallback
    if _DEVICE.fullmatch(value.split(".", 1)[0].rstrip(" ")):
        value = "_" + value
    return value


def _positive(value):
    return value if type(value) is int and value > 0 else None


def relative_path(track, source_kind, preset="auto", *, playlist_name=None,
                  all_artists=False, split_compilations=False, filename="auto", numbering="auto",
                  audio_format="mp3"):
    """Use preview metadata; fallback folder labels do not change audio tags."""
    if preset not in available_presets(source_kind):
        raise ValueError("Preset requires playlist context or is unknown")
    layout = _AUTO[source_kind] if preset == "auto" else preset
    folders, default_filename = _LAYOUTS[layout]
    if "playlist" in folders and not _text(playlist_name):
        raise ValueError("Playlist name is missing")
    if numbering not in {"auto", "album", "playlist", "none"}:
        raise ValueError("Unknown numbering mode")
    if numbering == "playlist" and source_kind != "playlist":
        raise ValueError("Playlist numbering requires playlist context")
    if filename == "auto":
        filename = default_filename
        if numbering in {"album", "playlist"} and not filename.startswith("number-"):
            filename = "number-" + filename
    if filename not in {"title", "artist-title", "number-title", "number-artist-title"}:
        raise ValueError("Unknown filename mode")
    artists = track.get("artists")
    artists = [_text(a) for a in artists if _text(a)] if isinstance(artists, (list, tuple)) else []
    artist = _component(", ".join(artists if all_artists else artists[:1]), "Unknown artist")
    album_artist = artist if split_compilations else _component(track.get("album_artist"), "Unknown album artist")
    parts = {
        "artist": artist, "album_artist": album_artist,
        "album": _component(track.get("album"), "Unknown album"),
        "playlist": _component(playlist_name, "Unknown playlist"),
    }
    title = _component(track.get("title"), "Unknown title")
    name = f"{artist} - {title}" if "artist-title" in filename else title
    if filename.startswith("number-") and numbering != "none":
        use_playlist = numbering == "playlist" or (numbering == "auto" and source_kind == "playlist" and "album" not in folders)
        number = _positive(track.get("list_position" if use_playlist else "track_number"))
        if number is not None:
            disc = _positive(track.get("disc_number"))
            multi = not use_playlist and disc is not None and (disc > 1 or (_positive(track.get("disc_count")) or 1) > 1)
            prefix = f"{disc:02d}-{number:02d}" if multi else f"{number:02d}"
            name = f"{prefix} - {name}"
    result = Path(*(parts[key] for key in folders), name + audio_suffix(audio_format))
    if any(len(part.encode("utf-8")) > 255 for part in result.parts):
        raise ValueError("Path component is too long")
    return result


def _key(name):
    return unicodedata.normalize("NFC", name.casefold())


def _redirect(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


@dataclass(frozen=True)
class PathPlan:
    relative: Path
    conflict: str | None = None


def plan_paths(root, tracks, source_kind, preset="auto", *, scope_prefix=None, **options):
    """Read-only snapshot. Existing files are conflicts, not verified duplicates.

    Publishing must separately recheck containment and use no-clobber creation.
    """
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose an existing destination directory")
    if scope_prefix is not None:
        scope_prefix = Path(scope_prefix)
        if (scope_prefix.anchor or len(scope_prefix.parts) != 1
                or _component(scope_prefix.name, "") != scope_prefix.name
                or scope_prefix.name in {".", ".."}):
            raise ValueError("Invalid playlist scope")
    reserved = {}
    directory_entries = {}
    plans = []
    for track in tracks:
        relative = relative_path(track, source_kind, preset, **options)
        if scope_prefix is not None:
            relative = scope_prefix / relative
        full = root / relative
        if len(str(full).encode("utf-16-le")) // 2 > 240 or len(str(full).encode("utf-8")) > 1023:
            raise ValueError("Destination path is too long; choose a shorter root or preset")
        conflict = None
        pending = {}
        parent = root
        for index, name in enumerate(relative.parts):
            leaf = index == len(relative.parts) - 1
            key = tuple(_key(part) for part in relative.parts[:index + 1])
            spelling = relative.parts[:index + 1]
            previous = reserved.get(key)
            if previous is not None and (leaf or previous[1] or previous[0] != spelling):
                conflict = "planned_collision"
                break
            if parent not in directory_entries:
                entries = {}
                if parent.is_dir():
                    for entry in parent.iterdir():
                        entries.setdefault(_key(entry.name), []).append(entry)
                directory_entries[parent] = entries
            matches = directory_entries[parent].get(_key(name), [])
            if matches:
                if any(_redirect(entry) for entry in matches):
                    conflict = "redirected_path"
                elif leaf:
                    conflict = "existing_path"
                elif (len(matches) != 1 or unicodedata.normalize("NFC", matches[0].name) != name
                      or not matches[0].is_dir()):
                    conflict = "directory_collision"
                if conflict:
                    break
            parent = matches[0] if matches else parent / name
            if not parent.resolve().is_relative_to(root):
                conflict = "redirected_path"
                break
            pending[key] = (spelling, leaf)
        if not conflict:
            reserved.update(pending)
        plans.append(PathPlan(relative, conflict))
    return plans
