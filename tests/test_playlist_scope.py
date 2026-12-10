import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from mutagen.id3 import ID3, WOAS
from spotdesk.playlist_scope import export_m3u8, load_playlist_scope
from spotdesk.publication import Destination

URL = "https://open.spotify.com/playlist/" + "A" * 22
TRACK = {"url": "https://open.spotify.com/track/" + "B" * 22,
         "title": "Song", "artists": ["Fixture"], "duration": 2, "list_position": 1}


class PlaylistScopeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "music"
        self.root.mkdir()
        self.state = self.base / "state"
        self.destination = Destination.capture(self.root)

    def load(self, url=URL, **options):
        return load_playlist_scope(self.destination, url, self.state, **options)

    def test_preview_and_distinct_scopes(self):
        scope = self.load()
        other = self.load(URL[:-22] + "a" * 22)
        other_layout = self.load(numbering="none")
        self.assertEqual(len({scope.folder, other.folder, other_layout.folder}), 3)
        plans = [item.plan([TRACK], None, playlist_name="Mix")[0]
                 for item in (scope, other, other_layout)]
        self.assertEqual([p.state for p in plans], ["missing"] * 3)
        self.assertEqual(len({p.relative for p in plans}), 3)
        self.assertFalse(self.state.exists())
        self.assertEqual(list(self.root.iterdir()), [])
        activated = scope.activate()
        self.assertEqual(self.load(), activated)
        self.assertEqual(self.load(URL + "?si=fixture"), activated)
        self.assertEqual(other.plan([TRACK], None, playlist_name="Mix")[0].state, "missing")

    def test_unowned_folder_and_missing_state_are_not_adopted(self):
        scope = self.load().activate()
        sentinel = scope.child.root / "sentinel"
        sentinel.write_bytes(b"untouched")
        scope.state_path.unlink()
        with self.assertRaises(ValueError):
            self.load()
        self.assertEqual(sentinel.read_bytes(), b"untouched")

    def test_replaced_scope_and_malformed_record_fail_closed(self):
        scope = self.load().activate()
        original = self.root / "original"
        scope.child.root.rename(original)
        scope.child.root.mkdir()
        with self.assertRaises(ValueError):
            self.load()
        scope.child.root.rmdir()
        original.rename(scope.child.root)
        record = json.loads(scope.state_path.read_text(encoding="utf-8"))
        record["paths"][TRACK["url"]] = "../outside.mp3"
        scope.state_path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.load()

    def test_unverified_file_is_not_recorded(self):
        scope = self.load().activate()
        entry = scope.plan([TRACK], None, playlist_name="Mix")[0]
        path = self.root / entry.relative
        path.parent.mkdir(parents=True)
        path.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            scope.record_published(entry.relative, TRACK, None)
        self.assertEqual(self.load().previous_paths, {})
        self.assertEqual(path.read_bytes(), b"corrupt")

    @unittest.skipUnless(shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"),
                         "FFmpeg unavailable")
    def test_real_association_reload_rename_and_repeat(self):
        ffmpeg = shutil.which("ffmpeg")
        self.assertIsNotNone(ffmpeg)
        scope = self.load().activate()
        entry = scope.plan([TRACK], ffmpeg, playlist_name="Mix")[0]
        path = self.root / entry.relative
        path.parent.mkdir(parents=True)
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=2", "-c:a", "libmp3lame",
                        str(path)], check=True)
        tags = ID3(path)
        tags.add(WOAS(url=TRACK["url"]))
        tags.save(path)
        original = path.read_bytes()
        scope.record_published(entry.relative, TRACK, ffmpeg)
        loaded = self.load()
        entries = loaded.plan([dict(TRACK, list_position=4), TRACK], ffmpeg,
                              playlist_name="Renamed mix")
        self.assertEqual([e.state for e in entries], ["existing", "existing"])
        self.assertEqual(entries[0].relative, entries[1].relative)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.load(URL[:-22] + "C" * 22).plan(
            [TRACK], ffmpeg, playlist_name="Mix")[0].state, "missing")
        exported, retained = export_m3u8(loaded, [TRACK, TRACK], ffmpeg)
        self.assertFalse(retained)
        self.assertEqual(exported.parent, loaded.child.root)
        line = "./" + path.relative_to(loaded.child.root).as_posix()
        self.assertEqual(exported.read_text(encoding="utf-8").splitlines(),
                         ["#EXTM3U", line, line])
        with self.assertRaises(FileExistsError):
            export_m3u8(loaded, [TRACK], ffmpeg)
        self.assertEqual(exported.read_text(encoding="utf-8").splitlines(),
                         ["#EXTM3U", line, line])
        # A late conflict at commit must preserve the newly appearing file.
        from spotdesk.publication import publish_playlist

        def late_conflict(destination, relative, job, staged, *, snapshot):
            (destination.root / relative).write_bytes(b"sentinel")
            return publish_playlist(destination, relative, job, staged, snapshot=snapshot)

        with patch("spotdesk.playlist_scope.publish_playlist", side_effect=late_conflict):
            with self.assertRaises(FileExistsError):
                export_m3u8(loaded, [TRACK], ffmpeg, "Late.m3u8")
        self.assertEqual((loaded.child.root / "Late.m3u8").read_bytes(), b"sentinel")
        self.assertEqual(path.read_bytes(), original)

    def test_incomplete_export_creates_no_file_or_job(self):
        scope = self.load().activate()
        with self.assertRaises(ValueError):
            export_m3u8(scope, [TRACK], None)
        self.assertEqual(list(scope.child.root.iterdir()), [])


    def test_legacy_mp3_hash_and_format_scopes(self):
        old_layout = dict(preset="auto", filename="auto", numbering="auto",
                          all_artists=False, split_compilations=False)

        def digest(value):
            return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                                             separators=(",", ":")).encode("utf-8")).hexdigest()

        legacy = self.load().activate()
        self.assertEqual(legacy.folder, "SpotDesk-" + URL.rsplit("/", 1)[1] + "-"
                         + digest([URL, old_layout])[:12])
        self.assertEqual(legacy.key, digest([str(self.destination.root),
                                             list(self.destination.identity), URL, old_layout]))
        self.assertEqual(self.load(audio_format="mp3"), legacy)
        folders = {legacy.folder}
        for fmt in ("flac", "m4a", "wav", "ogg", "opus"):
            scope = self.load(audio_format=fmt)
            self.assertNotIn(scope.folder, folders)
            folders.add(scope.folder)
            path = scope.plan([TRACK], None, playlist_name="Mix")[0].relative
            self.assertEqual(path.suffix, "." + fmt)
            self.assertFalse(scope.state_path.exists())
        self.assertEqual(self.load(), legacy)

    def test_wrong_extension_in_scope_record_is_rejected(self):
        scope = self.load(audio_format="flac").activate()
        record = json.loads(scope.state_path.read_text(encoding="utf-8"))
        record["paths"][TRACK["url"]] = scope.folder + "/wrong.mp3"
        scope.state_path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.load(audio_format="flac")
