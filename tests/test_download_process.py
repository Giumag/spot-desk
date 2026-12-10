"""Protected download controller tests, including optional real FFmpeg."""
from contextlib import nullcontext
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from spotdesk.download_process import DownloadProcess
from spotdesk.publication import Destination
from test_process_guard import windows_child_handle


@unittest.skipUnless(sys.platform in ("win32", "darwin"), "Target platforms only")
class DownloadProcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def run_controller(self, controller, destination, on_event=None, start=None):
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        results = []
        controller.finished.connect(lambda result: (results.append(result), loop.quit()))
        if on_event:
            controller.event.connect(on_event)
        try:
            if start is None:
                controller.start("invalid", destination, authorized=True)
            else:
                start()
            if not results:
                timer.start(15000)
                loop.exec()
            self.assertEqual(len(results), 1)
            self.assertFalse(controller.busy)
            return results[0]
        finally:
            timer.stop()
            if controller.busy:
                controller.cancel()
                controller._process.waitForFinished(5000)

    def test_real_guarded_worker_rejects_invalid_input(self):
        with tempfile.TemporaryDirectory() as root:
            result = self.run_controller(DownloadProcess(), root)
            self.assertEqual(result["code"], "invalid_input")
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_real_guarded_worker_rejects_replaced_root(self):
        from spotdesk.publication import Destination

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "selected"
            root.mkdir()
            captured = Destination.capture(root)
            root.rename(Path(tmp) / "original")
            root.mkdir()
            sentinel = root / "sentinel"
            sentinel.write_bytes(b"untouched")
            controller = DownloadProcess()
            result = self.run_controller(controller, root, start=lambda: controller.start(
                "https://open.spotify.com/track/" + "A" * 22, captured, authorized=True))
            self.assertEqual(result["code"], "invalid_input")
            self.assertEqual(list(root.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_bytes(), b"untouched")
            self.assertEqual(list((Path(tmp) / "original").iterdir()), [])

    def test_real_guarded_playlist_stdin_and_cancellation(self):
        from spotdesk.publication import Destination

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "music"
            root.mkdir()
            destination = Destination.capture(root)
            state = Path(tmp) / "state"
            payload = dict(operation="plan", root=str(destination.root), identity=list(destination.identity),
                           playlist_url="https://open.spotify.com/playlist/" + "P" * 22,
                           state_dir=str(state), playlist_name="Mix", layout={}, ffmpeg=None,
                           tracks=[{"url": "https://open.spotify.com/track/" + "A" * 22,
                                    "title": "Fixture", "artists": ["Artist"], "list_position": 1,
                                    "ignored": "x" * 40000}])
            controller = DownloadProcess()
            events = []
            result = self.run_controller(controller, root, events.append,
                                         start=lambda: controller.start_playlist(payload))
            self.assertEqual(result["event"], "playlist_done")
            self.assertEqual([e["event"] for e in events], ["playlist_scope", "playlist_entry"])
            self.assertEqual(events[1]["state"], "missing")
            self.assertFalse(state.exists())
            self.assertEqual(list(root.iterdir()), [])
            controller = DownloadProcess()
            def cancel_once(event):
                if not controller._cancelled:
                    controller.cancel()

            result = self.run_controller(controller, root, cancel_once,
                                         start=lambda: controller.start_playlist(payload))
            self.assertEqual(result["event"], "cancelled")
            self.assertEqual(list(root.iterdir()), [])

    def test_real_guarded_verification_rejects_unverified(self):
        from spotdesk.publication import Destination

        with tempfile.TemporaryDirectory() as root:
            controller = DownloadProcess()
            path = Path(root) / "existing.mp3"
            path.write_bytes(b"sentinel")
            result = self.run_controller(controller, root, start=lambda: controller.start_verification(
                Destination.capture(root), Path(path.name),
                {"url": "https://open.spotify.com/track/" + "A" * 22, "duration": 2}, "ffmpeg"))
            self.assertEqual(result["code"], "existing_unverified")
            self.assertEqual(path.read_bytes(), b"sentinel")
            self.assertEqual(list(Path(root).iterdir()), [path])

    @unittest.skipUnless(
        shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"),
        "FFmpeg integration test runs in controlled download CI",
    )
    def test_real_guarded_verification_accepts_audio(self):
        from mutagen.id3 import ID3, WOAS
        from spotdesk.duplicates import unchanged_existing_mp3
        from spotdesk.publication import Destination

        ffmpeg = shutil.which("ffmpeg")
        self.assertIsNotNone(ffmpeg)
        url = "https://open.spotify.com/track/" + "A" * 22
        with tempfile.TemporaryDirectory() as tmp:
            destination = Destination.capture(tmp)
            path = destination.root / "Existing.mp3"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=2", "-c:a", "libmp3lame",
                            str(path)], check=True, timeout=15)
            tags = ID3(path)
            tags.add(WOAS(url=url))
            tags.save(path)
            original = path.read_bytes()
            controller = DownloadProcess()
            result = self.run_controller(controller, tmp, start=lambda: controller.start_verification(
                destination, Path(path.name), {"url": url, "duration": 2}, ffmpeg))
            self.assertEqual(result["event"], "verified")
            self.assertEqual(result["path"], path.name)
            self.assertNotIn("job", result)
            self.assertTrue(unchanged_existing_mp3(destination.root, result["path"], result["snapshot"]))
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(destination.root.iterdir()), [path])

    def test_authorization_required(self):
        with tempfile.TemporaryDirectory() as root:
            controller = DownloadProcess()
            with self.assertRaises(ValueError):
                controller.start("invalid", root)

    @unittest.skipUnless(
        shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"),
        "FFmpeg integration test runs in conversion CI",
    )
    def test_cancel_during_real_ffmpeg_conversion(self):
        ffmpeg = shutil.which("ffmpeg")
        self.assertIsNotNone(ffmpeg)
        with tempfile.TemporaryDirectory() as root:
            controller = DownloadProcess()
            output = Path(root) / "partial.mp3"
            controller._command = lambda *args: (
                sys.executable, ["-m", "tools.process_tree_fixture", ffmpeg, str(output)]
            )
            state = {}
            def on_event(item):
                if item.get("stage") == "converting" and not state:
                    state["pid"] = item["pid"]
                    if sys.platform == "win32":
                        context = windows_child_handle(state["pid"], controller._guard)
                    else:
                        context = nullcontext()
                    state["context"] = context
                    try:
                        state["wait"] = context.__enter__()
                    except BaseException as exc:
                        state["error"] = exc
                    controller.cancel()

            try:
                result = self.run_controller(controller, root, on_event)
                self.assertEqual(result["event"], "cancelled", result)
                self.assertEqual(result["job"], str(Destination.capture(root).root))
                self.assertEqual(tuple(result["job_identity"]), Destination.capture(root).identity)
                self.assertIn("pid", state)
                if "error" in state:
                    raise state["error"]
                if sys.platform == "win32":
                    self.assertEqual(state["wait"](5000), 0)
                else:
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        check = subprocess.run(
                            ["ps", "-o", "stat=", "-p", str(state["pid"])],
                            capture_output=True, text=True, timeout=2,
                        )
                        if check.returncode == 1 or check.stdout.strip().startswith("Z"):
                            break
                        time.sleep(0.05)
                    else:
                        self.fail("FFmpeg process still active")
                self.assertFalse((Path(root) / "result.mp3").exists())
            finally:
                if "wait" in state:
                    state["context"].__exit__(None, None, None)

    def test_invalid_audio_options_do_not_start_process(self):
        with tempfile.TemporaryDirectory() as root:
            controller = DownloadProcess()
            with self.assertRaises(ValueError):
                controller.start("invalid", root, authorized=True, audio_format="flac", bitrate="320k")
            self.assertFalse(controller.busy)
            self.assertEqual(list(Path(root).iterdir()), [])

    @unittest.skipUnless(shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"), "FFmpeg unavailable")
    def test_guarded_flac_verification(self):
        from mutagen.flac import FLAC
        from spotdesk.duplicates import unchanged_existing_audio

        ffmpeg = shutil.which("ffmpeg")
        self.assertIsNotNone(ffmpeg)
        url = "https://open.spotify.com/track/" + "B" * 22
        with tempfile.TemporaryDirectory() as tmp:
            destination = Destination.capture(tmp)
            path = destination.root / "Existing.flac"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=2", "-c:a", "flac",
                            str(path)], check=True, timeout=15)
            audio = FLAC(path)
            audio["woas"] = url
            audio.save()
            original = path.read_bytes()
            controller = DownloadProcess()
            result = self.run_controller(controller, tmp, start=lambda: controller.start_verification(
                destination, Path(path.name), {"url": url, "duration": 2}, ffmpeg,
                audio_format="flac"))
            self.assertEqual(result["event"], "verified")
            self.assertTrue(unchanged_existing_audio(destination.root, result["path"], result["snapshot"],
                                                      audio_format="flac"))
            self.assertEqual(path.read_bytes(), original)
