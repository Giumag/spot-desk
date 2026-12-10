import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from spotdesk.download_probe import run_probe
from spotdesk.publication import Destination

URL = "https://open.spotify.com/track/0123456789ABCDEFGHIJKL"


class DownloadProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = io.StringIO()

    def run_job(self, url=URL):
        status = run_probe(url, self.root, "ffmpeg", self.output)
        return status, [json.loads(line) for line in self.output.getvalue().splitlines()]

    @patch("spotdesk.download_probe.shutil.which", return_value=None)
    def test_missing_ffmpeg_creates_no_job(self, which):
        status, events = self.run_job()
        self.assertEqual(status, 2)
        self.assertEqual(events[-1]["code"], "ffmpeg_missing")
        self.assertEqual(list(self.root.iterdir()), [])

    @patch("spotdesk.download_probe.download_track")
    def test_album_rejected_before_backend(self, download):
        status, events = self.run_job(URL.replace("/track/", "/album/"))
        self.assertEqual(status, 2)
        self.assertEqual(events[-1]["code"], "invalid_input")
        download.assert_not_called()

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.verify_audio")
    @patch("spotdesk.download_probe.download_track")
    def test_success_is_isolated_and_preserves_existing_files(self, download, verify, which):
        existing = self.root / "result.mp3"
        existing.write_bytes(b"existing")
        previous_home = os.environ.get("HOME")
        previous_cwd = Path.cwd()

        def fake(url, ffmpeg, emit):
            self.assertNotEqual(os.environ["HOME"], previous_home)
            self.assertEqual(Path.cwd().name, "work")
            emit("stage", stage="downloading")
            Path("audio.mp3").write_bytes(b"fixture")
            return Path("audio.mp3")

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 0)
        self.assertEqual([e["event"] for e in events], ["started", "stage", "completed"])
        result = Path(events[-1]["path"])
        self.assertEqual(result.read_bytes(), b"fixture")
        self.assertEqual(existing.read_bytes(), b"existing")
        self.assertEqual(os.environ.get("HOME"), previous_home)
        self.assertEqual(Path.cwd(), previous_cwd)
        verify.assert_called_once()

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_failed_download_does_not_publish_partial_file(self, download, which):
        def fake(*args):
            Path("audio.mp3").write_bytes(b"partial")
            return None

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 1)
        job = Path(events[-1]["job"])
        self.assertFalse((job / "result.mp3").exists())
        self.assertTrue((job / "work" / "audio.mp3").exists())

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_invalid_audio_does_not_publish(self, download, which):
        def fake(*args):
            Path("audio.mp3").write_bytes(b"not an mp3")
            return Path("audio.mp3")

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 1)
        self.assertFalse((Path(events[-1]["job"]) / "result.mp3").exists())

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_unexpected_path_is_rejected(self, download, which):
        other = self.root / "other.mp3"
        other.write_bytes(b"untouched")

        def fake(*args):
            Path("audio.mp3").write_bytes(b"partial")
            return other

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 1)
        self.assertEqual(other.read_bytes(), b"untouched")
        self.assertFalse((Path(events[-1]["job"]) / "result.mp3").exists())

    @patch("spotdesk.download_probe.download_track")
    def test_replaced_confirmed_root_rejected(self, download):
        root = self.root / "selected"
        root.mkdir()
        confirmed = Destination.capture(root)
        root.rename(self.root / "original")
        root.mkdir()
        sentinel = root / "sentinel"
        sentinel.write_bytes(b"untouched")
        status = run_probe(URL, confirmed.root, "ffmpeg", self.output,
                           destination_identity=confirmed.identity)
        self.assertEqual(status, 2)
        self.assertEqual(json.loads(self.output.getvalue())["code"], "invalid_input")
        self.assertEqual(list(root.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"untouched")
        download.assert_not_called()

    @patch("spotdesk.download_probe.download_track")
    def test_root_replaced_after_ffmpeg_lookup_rejected(self, download):
        root = self.root / "selected"
        root.mkdir()
        confirmed = Destination.capture(root)

        def replace(_):
            root.rename(self.root / "original")
            root.mkdir()
            (root / "sentinel").write_bytes(b"untouched")
            return "ffmpeg"

        with patch("spotdesk.download_probe.shutil.which", side_effect=replace):
            status = run_probe(URL, confirmed.root, "ffmpeg", self.output,
                               destination_identity=confirmed.identity)
        self.assertEqual(status, 1)
        self.assertEqual(list(root.iterdir()), [root / "sentinel"])
        self.assertEqual((root / "sentinel").read_bytes(), b"untouched")
        self.assertEqual(list((self.root / "original").iterdir()), [])
        download.assert_not_called()
