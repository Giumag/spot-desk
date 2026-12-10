import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mutagen.id3 import ID3, WOAS

from spotdesk.duplicates import (
    _same_open_file, inspect_existing_mp3, unchanged_existing_mp3, verified_existing_mp3,
)

URL = "https://open.spotify.com/track/" + "A" * 22
TRACK = {"url": URL, "duration": 2}
FFMPEG = shutil.which("ffmpeg")


class DuplicateSafetyTests(unittest.TestCase):
    def test_windows_path_and_handle_ctime_disagree(self):
        path = (1, 2, 100, 30, 1, 40)
        handle = (1, 2, 100, 30, 1, 50)
        with patch("spotdesk.duplicates.os.name", "nt"):
            self.assertTrue(_same_open_file(path, handle))
            for i in range(5):
                changed = list(handle)
                changed[i] += 1
                self.assertFalse(_same_open_file(path, tuple(changed)))
        with patch("spotdesk.duplicates.os.name", "posix"):
            self.assertFalse(_same_open_file(path, handle))

    def test_invalid_relative_and_missing_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            for relative in ("../outside.mp3", "C:/outside.mp3", "a\\b.mp3", "x.wav"):
                self.assertIsNone(verified_existing_mp3(tmp, relative, TRACK, "ffmpeg"))
            self.assertIsNone(verified_existing_mp3(tmp, "x.mp3", {"url": URL}, "ffmpeg"))

    def test_non_audio_is_not_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "song.mp3"
            ID3().save(path)
            tags = ID3(path)
            tags.add(WOAS(url=URL))
            tags.save(path)
            original = path.read_bytes()
            self.assertIsNone(verified_existing_mp3(tmp, path.name, TRACK, "ffmpeg"))
            self.assertEqual(path.read_bytes(), original)


@unittest.skipUnless(FFMPEG, "FFmpeg unavailable")
class DuplicateAudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.fixture.cleanup)
        cls.source = Path(cls.fixture.name) / "tone.mp3"
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=2", "-c:a", "libmp3lame",
                        str(cls.source)], check=True)
        tags = ID3(cls.source)
        tags.add(WOAS(url=URL))
        tags.save(cls.source)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.path = self.root / "Song.mp3"
        shutil.copyfile(self.source, self.path)

    def verify(self, track=TRACK, relative="Song.mp3", ffmpeg=FFMPEG):
        return verified_existing_mp3(self.root, relative, track, ffmpeg)

    def test_matching_audio_and_canonical_url(self):
        original = self.path.read_bytes()
        self.assertEqual(self.verify(dict(TRACK, url=URL + "?si=share")), self.path)
        self.assertEqual(self.path.read_bytes(), original)

    def test_worker_snapshot_rechecked(self):
        path, snapshot = inspect_existing_mp3(self.root, self.path.name, TRACK, FFMPEG)
        self.assertEqual(path, self.path)
        self.assertTrue(unchanged_existing_mp3(self.root, path.name, snapshot))
        self.assertFalse(unchanged_existing_mp3(self.root, "../Song.mp3", snapshot))
        with path.open("ab") as stream:
            stream.write(b"changed")
        self.assertFalse(unchanged_existing_mp3(self.root, path.name, snapshot))

    def test_different_track_duration_or_case(self):
        self.assertIsNone(self.verify(dict(TRACK, url=URL[:-1] + "B")))
        self.assertIsNone(self.verify(dict(TRACK, duration=4)))
        self.assertIsNone(self.verify(relative="song.mp3"))

    def test_missing_tag(self):
        tags = ID3(self.path)
        tags.delall("WOAS")
        tags.save(self.path)
        self.assertIsNone(self.verify())

    def test_truncated_audio(self):
        with self.path.open("r+b") as stream:
            stream.truncate(self.path.stat().st_size // 2)
        self.assertIsNone(self.verify())

    def test_decode_failure_and_no_decoder(self):
        self.assertIsNone(self.verify(ffmpeg=None))
        with patch("spotdesk.duplicates._decode_seconds", side_effect=subprocess.TimeoutExpired("ffmpeg", 60)):
            self.assertIsNone(self.verify())

    def test_hardlink_and_symlink_not_accepted(self):
        other = self.root / "other.mp3"
        try:
            other.hardlink_to(self.path)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertIsNone(self.verify())
        other.unlink()
        try:
            other.symlink_to(self.path)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertIsNone(self.verify(relative=other.name))

    def test_file_changes_during_decode(self):
        def change(stream, ffmpeg, audio_format):
            with self.path.open("ab") as output:
                output.write(b"changed")
            return 2
        with patch("spotdesk.duplicates._decode_seconds", side_effect=change):
            self.assertIsNone(self.verify())
