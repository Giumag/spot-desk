import os
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from spotdesk.publication import Destination, _file_snapshot, publish_verified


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

    def commit_hook(self, callback):
        if os.name == "nt":
            from spotdesk.windows_publication import rename_verified

            def commit(source, target, identity, snapshot=None):
                callback(target.name)
                return rename_verified(source, target, identity, snapshot)

            return patch("spotdesk.windows_publication.rename_verified", side_effect=commit)
        if sys.platform == "darwin":
            from spotdesk.publication import _mac_rename

            def commit(root_fd, source, target):
                callback(target.name)
                return _mac_rename(root_fd, source, target)

            return patch("spotdesk.publication._mac_rename", side_effect=commit)
        original = os.link

        def commit(source, name, **kwargs):
            callback(name)
            return original(source, name, **kwargs)

        return patch("spotdesk.publication.os.link", side_effect=commit)

    def test_no_clobber_at_final_operation(self):
        with self.commit_hook(lambda name: (self.root / name).write_bytes(b"late sentinel")):
            with self.assertRaises(FileExistsError):
                self.publish("Song.mp3")
        self.assertEqual((self.root / "Song.mp3").read_bytes(), b"late sentinel")
        self.assertEqual(self.source.read_bytes(), b"verified fixture")

    def test_failed_publication_retains_result(self):
        def fail(name):
            raise OSError("unsupported filesystem")

        with self.commit_hook(fail):
            with self.assertRaises(OSError):
                self.publish("Song.mp3")
        self.assertFalse((self.root / "Song.mp3").exists())
        self.assertTrue(self.source.exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux development link cleanup only")
    def test_cleanup_failure_does_not_hide_published_file(self):
        with patch("spotdesk.publication.os.unlink", side_effect=PermissionError):
            path, retained = self.publish("Song.mp3")
        self.assertTrue(retained)
        self.assertTrue(path.is_file())
        self.assertTrue(self.source.exists())

    @unittest.skipIf(os.name == "nt", "Unix directory descriptors")
    def test_symlink_swap_at_commit_does_not_follow_replacement(self):
        artist = self.root / "Artist"
        artist.mkdir()
        moved = self.root / "Moved"
        with tempfile.TemporaryDirectory() as outside:
            def swap(name):
                artist.rename(moved)
                artist.symlink_to(outside, target_is_directory=True)

            with self.commit_hook(swap), self.assertRaises((ValueError, OSError)):
                self.publish(Path("Artist", "Song.mp3"))
            self.assertEqual(list(Path(outside).iterdir()), [])
            self.assertEqual(self.source.read_bytes(), b"verified fixture")
            if sys.platform == "darwin":
                self.assertFalse((moved / "Song.mp3").exists())
            else:
                self.assertEqual((moved / "Song.mp3").read_bytes(), b"verified fixture")

    @unittest.skipUnless(os.name == "nt", "Windows directory sharing")
    def test_directory_cannot_be_renamed_during_commit(self):
        artist = self.root / "Artist"
        artist.mkdir()

        def swap(name):
            with self.assertRaises(OSError):
                artist.rename(self.root / "Moved")

        with self.commit_hook(swap):
            path, retained = self.publish(Path("Artist", "Song.mp3"))
        self.assertFalse(retained)
        self.assertEqual(path.read_bytes(), b"verified fixture")
        self.assertFalse((self.root / "Moved").exists())

    def test_canonically_equivalent_folder_reused(self):
        folder = self.root / "Cafe\u0301"
        folder.mkdir()
        path, retained = self.publish(Path("Café", "Song.mp3"))
        self.assertFalse(retained)
        self.assertEqual(path.read_bytes(), b"verified fixture")
        self.assertTrue((folder / "Song.mp3").exists())

    def test_preexisting_hardlinked_source_rejected(self):
        os.link(self.source, self.job / "other.mp3")
        with self.assertRaises(ValueError):
            self.publish("Song.mp3")
        self.assertTrue(self.source.exists())
        self.assertFalse((self.root / "Song.mp3").exists())


    def test_replaced_job_identity_rejected_before_publication(self):
        captured = Destination.capture(self.job)
        snapshot = _file_snapshot(self.source.lstat())
        self.job.rename(self.root / "old-job")
        self.job.mkdir()
        self.source.write_bytes(b"sentinel")
        with self.assertRaises(ValueError):
            publish_verified(self.destination, "Song.mp3", captured, self.source, snapshot=snapshot)
        self.assertEqual(self.source.read_bytes(), b"sentinel")
        self.assertEqual((self.root / "old-job" / "result.mp3").read_bytes(), b"verified fixture")
        self.assertFalse((self.root / "Song.mp3").exists())

    def test_modified_verified_file_rejected(self):
        captured = Destination.capture(self.job)
        snapshot = _file_snapshot(self.source.lstat())
        self.source.write_bytes(b"modified sentinel")
        with self.assertRaises(ValueError):
            publish_verified(self.destination, "Song.mp3", captured, self.source, snapshot=snapshot)
        self.assertEqual(self.source.read_bytes(), b"modified sentinel")
        self.assertFalse((self.root / "Song.mp3").exists())

    def test_captured_job_requires_verified_snapshot(self):
        with self.assertRaises(ValueError):
            publish_verified(self.destination, "Song.mp3", Destination.capture(self.job), self.source)
        self.assertTrue(self.source.exists())
