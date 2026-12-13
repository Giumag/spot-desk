"""Local, per-playlist association records, never a global audio library.

State files belong in the application's private local settings directory.
Preview is read-only. Creating a scope and recording an audio file are explicit
operations. Existing unowned directories and corrupt state fail closed.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import errno
import hashlib
import json
import os
from pathlib import Path
import tempfile
import uuid

from spotdesk.audio import audio_options
from spotdesk.duplicates import inspect_existing_audio, unchanged_existing_audio
from spotdesk.links import normalize_spotify_link
from spotdesk.paths import _key, available_presets
from spotdesk.playlist_update import (PlaylistEntry, _previous_absent, _valid_path,
                                      plan_playlist_update, render_m3u8)
from spotdesk.publication import (Destination, _file_snapshot, _identity, _ordinary, _relative,
                                  cleanup_empty_workspace, create_child_directory, publish_playlist)


class PlaylistBusy(RuntimeError):
    """Another SpotDesk worker owns the application-local mutation lock."""


@contextmanager
def playlist_mutation_lock(state_dir):
    """Serialize updates and exports across GUI instances.

    The zero-length lock file is never removed or truncated. The OS releases
    the advisory lock when the worker dies, including forced cancellation.
    State storage must be application-local, not a shared network directory.
    This is not a security boundary against a hostile same-account process.
    """
    state_dir = Path(state_dir)
    if not state_dir.is_absolute() or state_dir.resolve() != state_dir:
        raise ValueError("Invalid local playlist state directory")
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = Destination.capture(state_dir)
    directory.check()
    if directory.root != state_dir:
        raise ValueError("Redirected state directory")
    path = state_dir / ".mutation.lock"
    try:
        before = _ordinary(path.lstat(), directory=False)
        if before.st_nlink != 1 or before.st_size != 0:
            raise ValueError("Invalid playlist lock file")
    except FileNotFoundError:
        pass
    flags = (os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    fd = os.open(path, flags, 0o600)
    try:
        opened = _ordinary(os.fstat(fd), directory=False)
        current = _ordinary(path.lstat(), directory=False)
        if (opened.st_nlink != 1 or current.st_nlink != 1
                or opened.st_size != 0 or current.st_size != 0
                or _identity(opened) != _identity(current)):
            raise ValueError("Playlist lock file changed")
        directory.check()
        try:
            if os.name == "nt":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise PlaylistBusy("Another playlist operation is active") from exc
            raise
        directory.check()
        current = _ordinary(path.lstat(), directory=False)
        if _identity(current) != _identity(opened) or current.st_nlink != 1:
            raise ValueError("Playlist lock file changed")
        yield
    finally:
        os.close(fd)


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _unique_dict(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key in playlist state")
        result[key] = value
    return result


def _read_state(path):
    try:
        before = _ordinary(path.lstat(), directory=False)
    except FileNotFoundError:
        return None
    if before.st_nlink != 1:
        raise ValueError("Unexpected playlist state file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "r", encoding="utf-8") as stream:
        opened = _ordinary(os.fstat(stream.fileno()), directory=False)
        if _identity(opened) != _identity(before) or opened.st_nlink != 1:
            raise ValueError("Playlist state changed")
        record = json.load(stream, object_pairs_hook=_unique_dict)
        if not isinstance(record, dict):
            raise ValueError("Invalid playlist state")
    after = _ordinary(path.lstat(), directory=False)
    if (_identity(before), before.st_size, before.st_mtime_ns) != (
            _identity(after), after.st_size, after.st_mtime_ns):
        raise ValueError("Playlist state changed")
    return record


def _layout(preset, filename, numbering, all_artists, split_compilations, audio_format):
    audio_options(audio_format)
    if (preset not in available_presets("playlist")
            or filename not in {"auto", "title", "artist-title", "number-title", "number-artist-title"}
            or numbering not in {"auto", "album", "playlist", "none"}
            or type(all_artists) is not bool or type(split_compilations) is not bool):
        raise ValueError("Invalid playlist layout")
    layout = dict(preset=preset, filename=filename, numbering=numbering,
                  all_artists=all_artists, split_compilations=split_compilations)
    # Omit the default to preserve the exact legacy MP3 scope hash and record.
    if audio_format != "mp3":
        layout["audio_format"] = audio_format
    return layout


def _paths(record, folder, *, audio_format="mp3"):
    if not isinstance(record, dict):
        raise ValueError("Invalid playlist paths")
    result = {}
    seen = set()
    for url, raw in record.items():
        if (not isinstance(url, str) or normalize_spotify_link(url) != url or "/track/" not in url
                or not isinstance(raw, str) or not _valid_path(raw, audio_format=audio_format)):
            raise ValueError("Invalid playlist association")
        path = Path(raw)
        if len(path.parts) < 2 or path.parts[0] != folder:
            raise ValueError("Playlist association leaves its scope")
        key = tuple(_key(part) for part in path.parts)
        if key in seen:
            raise ValueError("Ambiguous playlist associations")
        seen.add(key)
        result[url] = path
    return result


@dataclass(frozen=True)
class PlaylistScope:
    destination: Destination
    playlist_url: str
    layout: dict
    folder: str
    state_path: Path
    key: str
    child: Destination | None
    previous_paths: dict

    @property
    def audio_format(self):
        return self.layout.get("audio_format", "mp3")

    def _record(self, paths):
        return {"version": 1, "key": self.key, "folder": self.folder,
                "identity": list(self.child.identity),
                "paths": {url: path.as_posix() for url, path in paths.items()}}

    def check(self):
        self.destination.check()
        expected_folder = ("SpotDesk-" + self.playlist_url.rsplit("/", 1)[1]
                           + "-" + _digest([self.playlist_url, self.layout])[:12])
        expected_key = _digest([str(self.destination.root), list(self.destination.identity),
                                self.playlist_url, self.layout])
        if (self.folder != expected_folder or self.key != expected_key
                or self.state_path.name != self.key + ".json"
                or (self.child is not None and self.child.root != self.destination.root / self.folder)):
            raise ValueError("Invalid playlist scope")
        matches = [p for p in self.destination.root.iterdir() if _key(p.name) == _key(self.folder)]
        if self.child is None:
            if matches or _read_state(self.state_path) is not None:
                raise ValueError("Playlist scope already exists; reload before proceeding")
        else:
            if len(matches) != 1 or matches[0].name != self.folder:
                raise ValueError("Playlist scope is missing or ambiguous")
            self.child.check()
            if _read_state(self.state_path) != self._record(self.previous_paths):
                raise ValueError("Playlist association changed; reload before proceeding")

    def plan(self, tracks, ffmpeg, *, playlist_name):
        """Read-only; call from a protected worker because audio is decoded."""
        self.check()
        entries = plan_playlist_update(self.destination.root, tracks, ffmpeg,
                                       playlist_name=playlist_name,
                                       scope_prefix=self.folder,
                                       previous_paths=self.previous_paths, **self.layout)
        self.check()
        return entries

    def activate(self):
        """After confirmation, exclusively create a new scope and its local record."""
        self.check()
        if self.child is not None:
            return self
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        child = create_child_directory(self.destination, self.folder)
        scope = PlaylistScope(self.destination, self.playlist_url, self.layout, self.folder,
                              self.state_path, self.key, child, {})
        # No overwrite. A failure leaves an unowned directory, which is not reused.
        with self.state_path.open("x", encoding="utf-8") as stream:
            stream.write(_json(scope._record({})))
            stream.flush()
            os.fsync(stream.fileno())
        scope.check()
        return scope

    def record_published(self, relative, track, ffmpeg):
        """Record a successfully published file, not an arbitrary unverified path.

        Caller must run off the UI thread after successful publication. Records
        are hints only; all future skips and exports require new verification.
        """
        self.check()
        if self.child is None:
            raise ValueError("Playlist scope not confirmed")
        url = normalize_spotify_link(track.get("url") or "")
        candidate = Path(relative)
        paths = {**self.previous_paths, url: candidate}
        _paths({key: value.as_posix() for key, value in paths.items()}, self.folder,
               audio_format=self.audio_format)
        previous = self.previous_paths.get(url)
        if (previous is not None and previous != candidate
                and not _previous_absent(self.destination.root, previous, audio_format=self.audio_format)):
            raise ValueError("Previous association still exists")
        verified = inspect_existing_audio(self.destination.root, candidate, track, ffmpeg,
                                          audio_format=self.audio_format)
        if verified is None:
            raise ValueError("Published audio could not be verified")
        actual, snapshot = verified
        paths[url] = actual.relative_to(self.destination.root)
        _paths({key: value.as_posix() for key, value in paths.items()}, self.folder,
               audio_format=self.audio_format)
        # Atomic replacement of our own application-local record only.
        # Never replace audio, exported playlists or unrecognized state.
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=self.state_path.parent, prefix=".spotdesk-state-",
                                         suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(_json(self._record(paths)))
            stream.flush()
            os.fsync(stream.fileno())
        self.check()
        if not unchanged_existing_audio(self.destination.root, paths[url], snapshot,
                                        audio_format=self.audio_format):
            raise ValueError("Published audio changed")
        os.replace(temporary, self.state_path)
        updated = PlaylistScope(self.destination, self.playlist_url, self.layout, self.folder,
                                self.state_path, self.key, self.child, paths)
        updated.check()
        return updated


def load_playlist_scope(destination, playlist_url, state_dir, *, preset="auto",
                        filename="auto", numbering="auto", all_artists=False,
                        split_compilations=False, audio_format="mp3"):
    """Reconcile a canonical playlist ID, captured root, and exact layout.

    The dedicated folder is stable across playlist renames. No state or folder
    is created during preview. A removed state file cannot authorize adoption.
    """
    destination.check()
    url = normalize_spotify_link(playlist_url)
    if "/playlist/" not in url:
        raise ValueError("Expected playlist URL")
    layout = _layout(preset, filename, numbering, all_artists, split_compilations, audio_format)
    folder = "SpotDesk-" + url.rsplit("/", 1)[1] + "-" + _digest([url, layout])[:12]
    key = _digest([str(destination.root), list(destination.identity), url, layout])
    state_path = Path(state_dir) / (key + ".json")
    record = _read_state(state_path)
    child = None
    previous_paths = {}
    if record is not None:
        if (not isinstance(record, dict) or set(record) != {"version", "key", "folder", "identity", "paths"}
                or type(record["version"]) is not int or record["version"] != 1
                or record["key"] != key or record["folder"] != folder
                or not isinstance(record["identity"], list) or len(record["identity"]) != 2
                or any(type(value) is not int for value in record["identity"])):
            raise ValueError("Invalid playlist scope record")
        child = Destination(destination.root / folder, tuple(record["identity"]))
        previous_paths = _paths(record["paths"], folder, audio_format=audio_format)
    scope = PlaylistScope(destination, url, layout, folder, state_path, key, child, previous_paths)
    scope.check()
    return scope


def export_m3u8(scope, tracks, ffmpeg, filename="Playlist.m3u8"):
    """Export a complete, verified playlist in its own scope, without overwrite.

    Call in a protected worker. Current order (including repeats) is supplied
    by the caller; every track must have a reverified local association. No
    download or implicit adoption happens here.
    """
    scope.check()
    if scope.child is None:
        raise ValueError("Playlist scope not confirmed")
    target = _relative(filename, ".m3u8")
    if len(target.parts) != 1:
        raise ValueError("Choose a filename, not a path")
    if any(_key(p.name) == _key(target.name) for p in scope.child.root.iterdir()):
        raise FileExistsError("Playlist already exists")
    entries = []
    snapshots = {}
    for track in tracks:
        url = normalize_spotify_link(track.get("url") or "")
        relative = scope.previous_paths.get(url)
        if relative is None:
            raise ValueError("Playlist contains unresolved tracks")
        verified = inspect_existing_audio(scope.destination.root, relative, track, ffmpeg,
                                          audio_format=scope.audio_format)
        if verified is None:
            raise ValueError("Playlist contains unverified tracks")
        actual, snapshot = verified
        actual = actual.relative_to(scope.destination.root)
        relative_to_scope = actual.relative_to(scope.folder)
        previous = snapshots.get(actual)
        if previous is not None and previous != snapshot:
            raise ValueError("Playlist audio changed during verification")
        snapshots[actual] = snapshot
        entries.append(PlaylistEntry(url, relative_to_scope, "existing"))
    if not entries:
        raise ValueError("Playlist contains no tracks")
    data = render_m3u8(entries, audio_format=scope.audio_format)
    scope.check()
    job = create_child_directory(scope.child, "spotdesk-probe-" + uuid.uuid4().hex)
    staged = job.root / "result.m3u8"
    job.check()
    with staged.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    scope.check()
    job.check()
    if not all(unchanged_existing_audio(scope.destination.root, relative, snapshot,
                                        audio_format=scope.audio_format)
               for relative, snapshot in snapshots.items()):
        raise ValueError("Playlist audio changed before export")
    snapshot = _file_snapshot(_ordinary(staged.lstat(), directory=False))
    final, retained = publish_playlist(scope.child, target, job, staged, snapshot=snapshot)
    scope.check()
    if not retained:
        try:
            if _file_snapshot(_ordinary(final.lstat(), directory=False))[:4] == snapshot[:4]:
                cleanup_empty_workspace(scope.child, job, {})
        except (OSError, ValueError):
            pass  # The export already committed; retain uncertain workspace.
    return final, retained
