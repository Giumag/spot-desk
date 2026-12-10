import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from spotdesk.publication import Destination, publish_verified


class PublicationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.destination = Destination.capture(self.root)
        self.job = self.root / "spotdesk-probe-fixture"
        self.job.mkdir()
        self.source = self.job / "result.mp3"
        self.source.write_bytes(b"verified fixture")

    def publish(self, relative):
        return publish_verified(self.destination, relative, self.job, self.source)

    def test_publishes_to_nested_path(self):
        path, retained = self.publish(Path("Artist", "Album", "01 - Song.mp3"))
        self.assertEqual(path.read_bytes(), b"verified fixture")
        self.assertFalse(retained)
        self.assertFalse(self.source.exists())

    def test_existing_file_is_not_replaced(self):
        existing = self.root / "SONG.MP3"
        existing.write_bytes(b"sentinel")
        with self.assertRaises(FileExistsError):
            self.publish("Song.mp3")
        self.assertEqual(existing.read_bytes(), b"sentinel")
        self.assertEqual(self.source.read_bytes(), b"verified fixture")

    def test_existing_folder_reused(self):
        (self.root / "Artist").mkdir()
        (self.root / "Artist" / "keep.txt").write_bytes(b"sentinel")
        self.publish(Path("Artist", "Song.mp3"))
        self.assertEqual((self.root / "Artist" / "keep.txt").read_bytes(), b"sentinel")

    def test_invalid_relative_paths(self):
        for path in ("../outside.mp3", "C:/outside.mp3", "CON.mp3", "Song.wav", "/outside.mp3"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.publish(path)
        self.assertTrue(self.source.exists())

    def test_unexpected_reported_result(self):
        with self.assertRaises(ValueError):
            publish_verified(self.destination, "Song.mp3", self.job, self.root / "other.mp3")
        self.assertTrue(self.source.exists())

    def test_file_blocking_directory(self):
        (self.root / "Artist").write_bytes(b"sentinel")
        with self.assertRaises(ValueError):
            self.publish(Path("Artist", "Song.mp3"))
        self.assertTrue(self.source.exists())

    def test_redirected_directory(self):
        with tempfile.TemporaryDirectory() as outside:
            try:
                (self.root / "Artist").symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Symlink unavailable: {exc}")
            with self.assertRaises(ValueError):
                self.publish(Path("Artist", "Song.mp3"))
            self.assertEqual(list(Path(outside).iterdir()), [])

    def test_replaced_root_is_rejected(self):
        selected = self.root / "selected"
        selected.mkdir()
        captured = Destination.capture(selected)
        job = selected / "spotdesk-probe-fixture"
        job.mkdir()
        source = job / "result.mp3"
        source.write_bytes(b"verified fixture")
        selected.rename(self.root / "old-root")
        selected.mkdir()
        with self.assertRaises(ValueError):
            publish_verified(captured, "Song.mp3", job, source)
        self.assertEqual(list(selected.iterdir()), [])

    def test_directory_case_conflict(self):
        (self.root / "ARTIST").mkdir()
        with self.assertRaises(FileExistsError):
            self.publish(Path("Artist", "Song.mp3"))
        self.assertTrue(self.source.exists())

    def test_redirected_source(self):
        self.source.unlink()
        outside = self.root / "sentinel.mp3"
        outside.write_bytes(b"sentinel")
        try:
            self.source.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"Symlink unavailable: {exc}")
        with self.assertRaises(ValueError):
            self.publish("Song.mp3")
        self.assertEqual(outside.read_bytes(), b"sentinel")
        self.assertFalse((self.root / "Song.mp3").exists())

    def test_no_clobber_at_final_operation(self):
        operation = "rename" if os.name == "nt" else "link"
        original = getattr(os, operation)

        def competing_writer(src, dst, **kwargs):
            Path(dst).write_bytes(b"late sentinel")
            return original(src, dst, **kwargs)

        with patch(f"spotdesk.publication.os.{operation}", side_effect=competing_writer):
            with self.assertRaises(FileExistsError):
                self.publish("Song.mp3")
        self.assertEqual((self.root / "Song.mp3").read_bytes(), b"late sentinel")
        self.assertEqual(self.source.read_bytes(), b"verified fixture")

    def test_failed_publication_retains_result(self):
        operation = "rename" if os.name == "nt" else "link"
        with patch(f"spotdesk.publication.os.{operation}", side_effect=OSError("unsupported filesystem")):
            with self.assertRaises(OSError):
                self.publish("Song.mp3")
        self.assertFalse((self.root / "Song.mp3").exists())
        self.assertTrue(self.source.exists())

    @unittest.skipIf(os.name == "nt", "Windows uses exclusive rename")
    def test_cleanup_failure_does_not_hide_published_file(self):
        with patch.object(Path, "unlink", side_effect=PermissionError):
            path, retained = self.publish("Song.mp3")
        self.assertTrue(retained)
        self.assertTrue(path.is_file())
        self.assertTrue(self.source.exists())
