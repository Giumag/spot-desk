import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from spotdesk.download_probe import create_job, isolated_workspace, run_probe
from spotdesk.publication import (Destination, _file_snapshot, cleanup_empty_workspace,
                                  publish_verified)

URL = "https://open.spotify.com/track/0123456789ABCDEFGHIJKL"


class DownloadProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = io.StringIO()

    def run_job(self, url=URL, **options):
        status = run_probe(url, self.root, "ffmpeg", self.output, **options)
        return status, [json.loads(line) for line in self.output.getvalue().splitlines()]

    def test_managed_cache_is_separate_and_restored_even_on_error(self):
        library = self.root / "library"
        library.mkdir()
        cache_root = self.root / "runtime-temp"
        cache_root.mkdir()
        managed = self.root / "managed" / "generation"
        managed.mkdir(parents=True)
        job = create_job(Destination.capture(library))
        captured = {}
        original_tempdir = tempfile.tempdir
        with patch("spotdesk.download_probe.managed_directory", return_value=managed), \
                patch("spotdesk.download_probe.tempfile.gettempdir", return_value=str(cache_root)), \
                patch.dict(os.environ, {"DENO_DIR": "previous"}):
            with self.assertRaisesRegex(RuntimeError, "fixture interruption"):
                with isolated_workspace(job, captured=captured):
                    cache = Path(os.environ["DENO_DIR"])
                    self.assertEqual(cache.parent, cache_root.resolve())
                    self.assertFalse(cache.is_relative_to(library.resolve()))
                    self.assertNotIn("temp/deno-cache", captured)
                    (cache / "unknown").write_bytes(b"retain")
                    raise RuntimeError("fixture interruption")
            self.assertEqual(os.environ["DENO_DIR"], "previous")
            self.assertEqual(tempfile.tempdir, original_tempdir)
        self.assertEqual((cache / "unknown").read_bytes(), b"retain")
        self.assertTrue(job.root.is_dir())

    def test_managed_cache_does_not_create_sibling_in_selected_temp_root(self):
        library = self.root / "library"
        library.mkdir()
        managed = self.root / "managed" / "generation"
        managed.mkdir(parents=True)
        job = create_job(Destination.capture(library))
        with patch("spotdesk.download_probe.managed_directory", return_value=managed), \
                patch("spotdesk.download_probe.tempfile.gettempdir", return_value=str(library)):
            with isolated_workspace(job):
                cache = Path(os.environ["DENO_DIR"])
                self.assertEqual(cache.parent, managed.parent.resolve())
        self.assertEqual(list(library.resolve().iterdir()), [job.root])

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
    @patch("spotdesk.download_probe.download_track")
    def test_success_is_isolated_and_preserves_existing_files(self, download, which):
        existing = self.root / "result.mp3"
        existing.write_bytes(b"existing")
        previous_home = os.environ.get("HOME")
        previous_cwd = Path.cwd()
        previous_tempdir = tempfile.tempdir
        previous_temp_env = {key: os.environ.get(key) for key in ("TMPDIR", "TMP", "TEMP")}

        def fake(url, ffmpeg, emit, *, audio_format, bitrate):
            self.assertEqual((audio_format, bitrate), ("mp3", "auto"))
            self.assertNotEqual(os.environ["HOME"], previous_home)
            self.assertEqual(Path.cwd().name, "work")
            self.assertEqual(Path(tempfile.gettempdir()), Path.cwd().parent / "temp")
            self.assertTrue(all(Path(os.environ[key]) == Path.cwd().parent / "temp"
                                for key in ("TMPDIR", "TMP", "TEMP")))
            # Exercise the actual pinned upstream path helpers in a fresh
            # process, without network, using the inherited isolated HOME.
            import subprocess
            import sys
            subprocess.run([sys.executable, "-c",
                            "from spotdl.utils.config import get_temp_path; "
                            "from pathlib import Path; "
                            "assert get_temp_path() == Path.home() / '.spotdl' / 'temp'"],
                           check=True, timeout=30)
            emit("stage", stage="downloading")
            Path("audio.mp3").write_bytes(b"fixture")
            path = Path.cwd() / "audio.mp3"
            return path, _file_snapshot(path.lstat())

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 0)
        self.assertEqual([e["event"] for e in events], ["started", "stage", "completed"])
        result = Path(events[-1]["path"])
        self.assertEqual(result.read_bytes(), b"fixture")
        self.assertEqual(existing.read_bytes(), b"existing")
        self.assertEqual(os.environ.get("HOME"), previous_home)
        self.assertEqual(Path.cwd(), previous_cwd)
        self.assertEqual(tempfile.tempdir, previous_tempdir)
        self.assertEqual({key: os.environ.get(key) for key in previous_temp_env}, previous_temp_env)
        self.assertEqual(events[0]["job_identity"], list(Destination.capture(result.parent).identity))
        self.assertEqual(events[-1]["snapshot"], list(_file_snapshot(result.lstat())))
        job = Destination(result.parent, tuple(events[0]["job_identity"]))
        directories = events[-1]["workspace_dirs"]
        self.assertEqual(set(directories), {"home", "work", "temp", "home/.spotdl", "home/.spotdl/temp"})
        for name, identity in directories.items():
            self.assertEqual(identity, list(Destination.capture(job.root / name).identity))
        destination = Destination.capture(self.root)
        published, retained = publish_verified(destination, "organized.mp3", job, result,
                                               snapshot=events[-1]["snapshot"])
        self.assertFalse(retained)
        self.assertEqual(published.read_bytes(), b"fixture")
        # Characterize the original bug: publication alone leaves the workspace.
        self.assertTrue(job.root.is_dir())
        cleaned = cleanup_empty_workspace(destination, job, directories)
        self.assertEqual(cleaned, os.name == "nt")
        self.assertEqual(job.root.exists(), os.name != "nt")
        self.assertEqual(existing.read_bytes(), b"existing")

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_failed_download_does_not_publish_partial_file(self, download, which):
        previous_cwd = Path.cwd()
        previous_tempdir = tempfile.tempdir
        previous_env = {key: os.environ.get(key) for key in
                        ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                         "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "TMPDIR", "TMP", "TEMP")}

        def fake(*args, **kwargs):
            Path("audio.mp3").write_bytes(b"partial")
            (Path(tempfile.gettempdir()) / "partial.tmp").write_bytes(b"temporary")
            return None

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 1)
        job = Path(events[-1]["job"])
        self.assertFalse((job / "result.mp3").exists())
        self.assertEqual((job / "work" / "audio.mp3").read_bytes(), b"partial")
        self.assertEqual((job / "temp" / "partial.tmp").read_bytes(), b"temporary")
        self.assertEqual(Path.cwd(), previous_cwd)
        self.assertEqual(tempfile.tempdir, previous_tempdir)
        self.assertEqual({key: os.environ.get(key) for key in previous_env}, previous_env)

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_invalid_audio_does_not_publish(self, download, which):
        def fake(*args, **kwargs):
            Path("audio.mp3").write_bytes(b"not an mp3")
            return None

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 1)
        self.assertFalse((Path(events[-1]["job"]) / "result.mp3").exists())

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_unexpected_path_is_rejected(self, download, which):
        other = self.root / "other.mp3"
        other.write_bytes(b"untouched")

        def fake(*args, **kwargs):
            Path("audio.mp3").write_bytes(b"partial")
            return other, _file_snapshot(other.lstat())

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


    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_internal_staging_conflict_keeps_both_files(self, download, which):
        def fake(*args, **kwargs):
            Path("audio.mp3").write_bytes(b"fixture")
            (Path.cwd().parent / "result.mp3").write_bytes(b"sentinel")
            path = Path.cwd() / "audio.mp3"
            return path, _file_snapshot(path.lstat())

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 1)
        job = Path(events[-1]["job"])
        self.assertEqual((job / "result.mp3").read_bytes(), b"sentinel")
        self.assertEqual((job / "work" / "audio.mp3").read_bytes(), b"fixture")

    @patch("spotdesk.download_probe.download_track")
    def test_invalid_audio_options_create_no_job(self, download):
        status, events = self.run_job(audio_format="flac", bitrate="320k")
        self.assertEqual(status, 2)
        self.assertEqual(events[-1]["code"], "invalid_input")
        self.assertEqual(list(self.root.iterdir()), [])
        download.assert_not_called()

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_verified_format_and_rate_forwarded(self, download, which):
        def fake(url, ffmpeg, emit, *, audio_format, bitrate):
            self.assertEqual((audio_format, bitrate), ("flac", "disable"))
            path = Path.cwd() / "audio.flac"
            path.write_bytes(b"verified fixture")
            return path, _file_snapshot(path.lstat())

        download.side_effect = fake
        status, events = self.run_job(audio_format="flac")
        self.assertEqual(status, 0)
        self.assertEqual(Path(events[-1]["path"]).name, "result.flac")

    @patch("spotdesk.download_probe.shutil.which", return_value="ffmpeg")
    @patch("spotdesk.download_probe.download_track")
    def test_verified_snapshot_change_blocks_staging(self, download, which):
        def fake(*args, **kwargs):
            path = Path.cwd() / "audio.mp3"
            path.write_bytes(b"verified")
            snapshot = _file_snapshot(path.lstat())
            path.write_bytes(b"changed after verification")
            return path, snapshot

        download.side_effect = fake
        status, events = self.run_job()
        self.assertEqual(status, 1)
        job = Path(events[-1]["job"])
        self.assertFalse((job / "result.mp3").exists())
        self.assertEqual((job / "work" / "audio.mp3").read_bytes(),
                         b"changed after verification")
