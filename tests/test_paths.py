import tempfile
import unittest
from pathlib import Path

from spotdesk.paths import available_presets, plan_paths, relative_path


TRACK = {"title": "Song", "artists": ["Singer", "Guest"], "album": "Record",
         "album_artist": "Various Artists", "track_number": 3, "disc_number": 1,
         "disc_count": 1, "list_position": 7}


class PathTests(unittest.TestCase):
    def test_auto(self):
        for kind, expected in {"track": "Singer - Song.mp3", "album": "Various Artists/Record/03 - Song.mp3",
                               "artist": "Various Artists/Record/03 - Song.mp3", "playlist": "Mix/07 - Singer - Song.mp3"}.items():
            with self.subTest(kind=kind):
                self.assertEqual(relative_path(TRACK, kind, playlist_name="Mix").as_posix(), expected)

    def test_manual_presets(self):
        expected = {"flat": "Singer - Song.mp3", "artist": "Singer/Song.mp3",
                    "album": "Record/03 - Singer - Song.mp3", "artist-album": "Various Artists/Record/03 - Song.mp3",
                    "album-artist": "Record/Singer/Song.mp3", "playlist": "Mix/07 - Singer - Song.mp3",
                    "playlist-artist": "Mix/Singer/Song.mp3", "playlist-album": "Mix/Record/03 - Song.mp3",
                    "playlist-artist-album": "Mix/Various Artists/Record/03 - Song.mp3"}
        for preset, path in expected.items():
            with self.subTest(preset=preset):
                self.assertEqual(relative_path(TRACK, "playlist", preset, playlist_name="Mix").as_posix(), path)

    def test_playlist_context(self):
        self.assertNotIn("playlist", available_presets("album"))
        with self.assertRaises(ValueError):
            relative_path(TRACK, "album", "playlist", playlist_name="Mix")
        with self.assertRaises(ValueError):
            relative_path(TRACK, "playlist")

    def test_compilation_and_artists(self):
        second = dict(TRACK, artists=["Other"])
        self.assertEqual(relative_path(TRACK, "album").parent, relative_path(second, "album").parent)
        self.assertEqual(relative_path(TRACK, "album", split_compilations=True).parts[0], "Singer")
        self.assertEqual(relative_path(TRACK, "track", all_artists=True).name, "Singer, Guest - Song.mp3")

    def test_disc_and_numbering(self):
        self.assertEqual(relative_path(dict(TRACK, disc_count=2), "album").name, "01-03 - Song.mp3")
        self.assertEqual(relative_path(dict(TRACK, disc_number=2), "album").name, "02-03 - Song.mp3")
        self.assertEqual(relative_path(TRACK, "playlist", "playlist-album", playlist_name="Mix", numbering="playlist").name, "07 - Song.mp3")
        self.assertEqual(relative_path(TRACK, "album", numbering="none").name, "Song.mp3")
        self.assertEqual(relative_path(TRACK, "track", filename="number-title").name, "03 - Song.mp3")
        self.assertEqual(relative_path(TRACK, "track", numbering="album").name, "03 - Singer - Song.mp3")

    def test_missing_values(self):
        self.assertEqual(relative_path({}, "album").as_posix(), "Unknown album artist/Unknown album/Unknown title.mp3")
        self.assertEqual(relative_path(dict(TRACK, track_number=True), "album").name, "Song.mp3")

    def test_unicode_and_windows_names(self):
        self.assertEqual(relative_path(dict(TRACK, title="Cafe\u0301 🎵"), "track", filename="title").name, "Café 🎵.mp3")
        for name in ("CON", "NUL.txt", "com¹", "LPT9", "CONOUT$", "AUX .txt"):
            with self.subTest(name=name):
                self.assertTrue(relative_path(dict(TRACK, title=name), "track", filename="title").name.startswith("_"))
        self.assertEqual(relative_path(dict(TRACK, title='a:b*?"<>|\x00. '), "track", filename="title").name, "a_b_______.mp3")

    def test_traversal_and_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            track = dict(TRACK, title="../x", album="C:\\outside", album_artist="/../")
            plan = plan_paths(root, [track], "album")[0]
            self.assertIsNone(plan.conflict)
            self.assertTrue((root / plan.relative).resolve().is_relative_to(root.resolve()))
            self.assertEqual(list(root.iterdir()), [])

    def test_existing_paths_and_case_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            existing = root / "SINGER - SONG.MP3"
            existing.write_bytes(b"sentinel")
            self.assertEqual(plan_paths(root, [TRACK], "track")[0].conflict, "existing_path")
            (root / "Various Artists").write_bytes(b"folder blocker")
            self.assertEqual(plan_paths(root, [TRACK], "album")[0].conflict, "directory_collision")
            self.assertEqual(existing.read_bytes(), b"sentinel")

    def test_canonically_equivalent_directory_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Cafe\u0301"
            folder.mkdir()
            track = dict(TRACK, artists=["Café"])
            self.assertIsNone(plan_paths(tmp, [track], "track", "artist")[0].conflict)
            (folder / "Song.mp3").write_bytes(b"sentinel")
            self.assertEqual(plan_paths(tmp, [track], "track", "artist")[0].conflict, "existing_path")

    def test_planned_collisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            plans = plan_paths(tmp, [TRACK, dict(TRACK, title="SONG"), dict(TRACK, title="Other")], "track")
            self.assertEqual([p.conflict for p in plans], [None, "planned_collision", None])
            plans = plan_paths(tmp, [TRACK, dict(TRACK, album_artist="VARIOUS ARTISTS", title="Other")], "album")
            self.assertEqual(plans[1].conflict, "planned_collision")
            plans = plan_paths(tmp, [dict(TRACK, title="Café"), dict(TRACK, title="Cafe\u0301")], "track")
            self.assertEqual(plans[1].conflict, "planned_collision")

    def test_symlink_blocks_outside_root(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
            root = Path(tmp)
            try:
                (root / "Various Artists").symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Symlink creation unavailable: {exc}")
            self.assertEqual(plan_paths(root, [TRACK], "album")[0].conflict, "redirected_path")
            self.assertEqual(list(Path(outside).iterdir()), [])

    def test_long_paths_and_invalid_options(self):
        with self.assertRaises(ValueError):
            relative_path(dict(TRACK, title="🎵" * 80), "track")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                plan_paths(tmp, [dict(TRACK, title="x" * 230)], "track")
        with self.assertRaises(ValueError):
            relative_path(TRACK, "track", filename="../bad")

    def test_formats_keep_names_and_collisions_separate(self):
        for fmt in ("mp3", "m4a", "flac", "wav", "ogg", "opus"):
            with self.subTest(format=fmt), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                expected = "Singer - Song." + fmt
                self.assertEqual(relative_path(TRACK, "track", audio_format=fmt).name, expected)
                path = root / expected
                path.write_bytes(b"existing")
                self.assertEqual(plan_paths(root, [TRACK], "track", audio_format=fmt)[0].conflict,
                                 "existing_path")
                other = "flac" if fmt == "mp3" else "mp3"
                self.assertIsNone(plan_paths(root, [TRACK], "track", audio_format=other)[0].conflict)
                self.assertEqual(path.read_bytes(), b"existing")
        with self.assertRaises(ValueError):
            relative_path(TRACK, "track", audio_format="../mp3")
