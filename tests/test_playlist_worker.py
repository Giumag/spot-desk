import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from mutagen.id3 import ID3, WOAS
from mutagen.flac import FLAC
from spotdesk.playlist_scope import PlaylistBusy, playlist_mutation_lock
from spotdesk.playlist_worker import TrackDownloadFailed, download_one, run_playlist
from spotdesk.publication import Destination, _file_snapshot, create_child_directory

PLAYLIST = "https://open.spotify.com/playlist/" + "P" * 22


def track(letter, position):
    return {"url": "https://open.spotify.com/track/" + letter * 22, "title": letter,
            "artists": ["Fixture"], "duration": 2, "list_name": "Mix", "list_position": position}


class PlaylistWorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "music"
        self.root.mkdir()
        self.state = self.root.parent / "state"
        self.tracks = [track("A", 1), track("B", 2), track("A", 3)]
        destination = Destination.capture(self.root)
        self.payload = dict(operation="plan", root=str(self.root), identity=list(destination.identity),
                            playlist_url=PLAYLIST, state_dir=str(self.state),
                            playlist_name="Mix", tracks=self.tracks, layout={}, ffmpeg=shutil.which("ffmpeg"),
                            unavailable_returned=0)

    def invoke(self, **overrides):
        output = io.StringIO()
        status = run_playlist(dict(self.payload, **overrides), output)
        return status, [json.loads(line) for line in output.getvalue().splitlines()]

    def plan(self, **overrides):
        status, events = self.invoke(**overrides)
        self.assertEqual(status, 0, events)
        self.assertEqual(events[-1]["event"], "playlist_done")
        scope = events[0]
        self.assertEqual(scope["event"], "playlist_scope")
        entries = [{key: event[key] for key in ("url", "relative", "state", "conflict")}
                   for event in events[1:-1]]
        return dict(folder=scope["folder"], scope_identity=scope["identity"], entries=entries)

    def test_plan_and_confirmation_are_read_only(self):
        plan = self.plan()
        self.assertEqual([e["state"] for e in plan["entries"]], ["missing"] * 3)
        self.assertEqual(plan["entries"][0], plan["entries"][2])
        self.assertFalse(self.state.exists())
        self.assertEqual(list(self.root.iterdir()), [])
        with patch("spotdesk.playlist_worker.download_one") as download:
            status, events = self.invoke(operation="update", selected=[0], ffmpeg="ffmpeg", **plan)
            self.assertNotEqual(status, 0)
            download.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_changed_plan_rejected_before_download(self):
        plan = self.plan()
        plan["entries"][0]["relative"] = "elsewhere.mp3"
        with patch("spotdesk.playlist_worker.download_one") as download:
            status, events = self.invoke(operation="update", selected=[0], authorized=True,
                                         ffmpeg="ffmpeg", **plan)
            self.assertEqual(events[-1]["code"], "playlist_changed")
            download.assert_not_called()
        self.assertNotEqual(status, 0)
        self.assertFalse(self.state.exists())

    def test_export_rejects_unavailable_metadata(self):
        plan = self.plan()
        status, events = self.invoke(operation="export", filename="Mix.m3u8",
                                     unavailable_returned=1, ffmpeg="ffmpeg", **plan)
        self.assertNotEqual(status, 0)
        self.assertEqual(events[-1]["event"], "error")
        self.assertEqual(list(self.root.iterdir()), [])

    @unittest.skipUnless(shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"), "FFmpeg unavailable")
    def test_real_audio_selected_missing_repeat_reorder_and_export(self):
        self.assertIsNotNone(self.payload["ffmpeg"])
        calls = []

        def fixture(track, destination, ffmpeg, emit, **options):
            calls.append(track["url"])
            job = create_child_directory(destination, "spotdesk-probe-fixture-" + str(len(calls)))
            path = job.root / "result.mp3"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                            "-c:a", "libmp3lame", str(path)], check=True)
            tags = ID3(path)
            tags.add(WOAS(url=track["url"]))
            tags.save(path)
            directories = {name: create_child_directory(job, name).identity
                           for name in ("home", "work", "temp")}
            return job, str(path), _file_snapshot(path.lstat()), directories

        with patch("spotdesk.playlist_worker.download_one", side_effect=fixture):
            plan = self.plan()
            status, events = self.invoke(operation="update", selected=[0, 2], authorized=True, **plan)
            self.assertEqual(status, 0, events)
            self.assertEqual(events[-1]["completed"], 1)
            scope_root = self.root / plan["folder"]
            if os.name == "nt":
                self.assertFalse((scope_root / "spotdesk-probe-fixture-1").exists())
            a = self.root / plan["entries"][0]["relative"]
            original = a.read_bytes()
            plan = self.plan()
            self.assertEqual([e["state"] for e in plan["entries"]], ["existing", "missing", "existing"])
            status, events = self.invoke(operation="export", filename="Mix.m3u8", **plan)
            self.assertNotEqual(status, 0)
            status, events = self.invoke(operation="update", selected=[0, 1, 2], authorized=True, **plan)
            self.assertEqual(status, 0, events)
            self.assertEqual((events[-1]["completed"], events[-1]["skipped"]), (1, 1))
            self.assertEqual(
                [(e["index"], e["completed"], e["skipped"]) for e in events
                 if e["event"] == "playlist_progress" and "completed" in e],
                [(0, 0, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1)],
            )
            self.assertEqual(calls, [self.tracks[0]["url"], self.tracks[1]["url"]])
            reordered = [track("B", 1), track("A", 2), track("B", 3)]
            plan = self.plan(tracks=reordered)
            self.assertEqual([e["state"] for e in plan["entries"]], ["existing"] * 3)
            status, events = self.invoke(operation="export", tracks=reordered, filename="Mix.m3u8", **plan)
            self.assertEqual(status, 0, events)
            exported = Path(events[-1]["path"])
            self.assertEqual(exported.read_text(encoding="utf-8").splitlines(),
                             ["#EXTM3U"] + ["./" + Path(e["relative"]).relative_to(plan["folder"]).as_posix()
                                           for e in plan["entries"]])
            self.assertEqual(a.read_bytes(), original)
            if os.name == "nt":
                self.assertFalse(any(scope_root.glob("spotdesk-probe-*")))
            status, events = self.invoke(operation="export", tracks=reordered, filename="Mix.m3u8", **plan)
            self.assertNotEqual(status, 0)
            self.assertEqual(events[-1]["code"], "playlist_conflict")

    @unittest.skipUnless(shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"), "FFmpeg unavailable")
    def test_late_conflict_preserves_audio_and_stops_batch(self):
        plan = self.plan()
        target = self.root / plan["entries"][0]["relative"]

        def fixture(track, destination, ffmpeg, emit, **options):
            job = create_child_directory(destination, "spotdesk-probe-late")
            path = job.root / "result.mp3"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                            "-c:a", "libmp3lame", str(path)], check=True)
            tags = ID3(path)
            tags.add(WOAS(url=track["url"]))
            tags.save(path)
            target.parent.mkdir(parents=True)
            target.write_bytes(b"sentinel")
            directories = {name: create_child_directory(job, name).identity
                           for name in ("home", "work", "temp")}
            return job, str(path), _file_snapshot(path.lstat()), directories

        with patch("spotdesk.playlist_worker.download_one", side_effect=fixture) as download:
            status, events = self.invoke(operation="update", selected=[0, 1], authorized=True, **plan)
            self.assertNotEqual(status, 0)
            self.assertEqual(events[-1]["code"], "playlist_conflict")
            download.assert_called_once()
        self.assertEqual(target.read_bytes(), b"sentinel")
        self.assertTrue((self.root / plan["folder"] / "spotdesk-probe-late" / "result.mp3").is_file())
        self.assertFalse((self.root / plan["entries"][1]["relative"]).exists())


    @unittest.skipUnless(shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"), "FFmpeg unavailable")
    def test_interrupted_association_preserves_audio_and_requires_reanalysis(self):
        plan = self.plan()
        calls = []

        def fixture(track, destination, ffmpeg, emit, **options):
            calls.append(track["url"])
            job = create_child_directory(destination, "spotdesk-probe-recovery-" + str(len(calls)))
            path = job.root / "result.mp3"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                            "-c:a", "libmp3lame", str(path)], check=True)
            tags = ID3(path)
            tags.add(WOAS(url=track["url"]))
            tags.save(path)
            directories = {name: create_child_directory(job, name).identity
                           for name in ("home", "work", "temp")}
            return job, str(path), _file_snapshot(path.lstat()), directories

        replace = os.replace

        def fail_second_association(source, target):
            record = json.loads(Path(source).read_text(encoding="utf-8"))
            if self.tracks[1]["url"] in record["paths"]:
                raise OSError("Simulated interruption before record replacement")
            return replace(source, target)

        with patch("spotdesk.playlist_worker.download_one", side_effect=fixture):
            with patch("spotdesk.playlist_scope.os.replace", side_effect=fail_second_association):
                status, events = self.invoke(operation="update", selected=[0, 1, 2],
                                             authorized=True, **plan)
            self.assertNotEqual(status, 0)
            self.assertEqual(events[-1]["code"], "playlist_record_failed")
            self.assertEqual(events[-1]["completed"], 1)
            first = self.root / plan["entries"][0]["relative"]
            second = self.root / plan["entries"][1]["relative"]
            first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
            self.assertTrue((self.root / plan["folder"] / "spotdesk-probe-recovery-2").is_dir())
            self.assertEqual(calls, [self.tracks[0]["url"], self.tracks[1]["url"]])
            temporary_records = list(self.state.glob(".spotdesk-state-*.tmp"))
            self.assertEqual(len(temporary_records), 1)
            self.assertIn(self.tracks[1]["url"], json.loads(
                temporary_records[0].read_text(encoding="utf-8"))["paths"])

            plan = self.plan()
            self.assertEqual([e["state"] for e in plan["entries"]],
                             ["existing", "conflict", "existing"])
            status, events = self.invoke(operation="export", filename="Mix.m3u8", **plan)
            self.assertNotEqual(status, 0)
            self.assertEqual(second.read_bytes(), second_bytes)
            status, events = self.invoke(operation="update", selected=[1], authorized=True, **plan)
            self.assertNotEqual(status, 0)
            self.assertEqual(events[-1]["code"], "playlist_conflict")
            self.assertEqual(len(calls), 2)

            # Simulate the user's explicit, non-destructive conflict resolution.
            preserved = self.root / "preserved-B.mp3"
            second.rename(preserved)
            plan = self.plan()
            self.assertEqual([e["state"] for e in plan["entries"]],
                             ["existing", "missing", "existing"])
            status, events = self.invoke(operation="update", selected=[1], authorized=True, **plan)
            self.assertEqual(status, 0, events)
            self.assertEqual(events[-1]["completed"], 1)
            self.assertEqual(calls, [self.tracks[0]["url"], self.tracks[1]["url"], self.tracks[1]["url"]])
            self.assertEqual(first.read_bytes(), first_bytes)
            self.assertEqual(preserved.read_bytes(), second_bytes)
            self.assertTrue(temporary_records[0].exists())
            self.assertEqual([e["state"] for e in self.plan()["entries"]], ["existing"] * 3)

    def test_child_failure_requires_explicit_error_and_confirmed_workspace(self):
        destination = Destination.capture(self.root)
        job = create_child_directory(destination, "spotdesk-probe-failed")
        item = self.tracks[0]
        started = dict(event="started", job=str(job.root), job_identity=list(job.identity), url=item["url"])
        failed = dict(event="error", code="download_failed", job=str(job.root))

        def invoke(events, code):
            with patch("spotdesk.playlist_worker.subprocess.Popen") as popen:
                child = popen.return_value.__enter__.return_value
                child.stdout = [json.dumps(event).encode() + b"\n" for event in events]
                child.wait.return_value = code
                return download_one(item, destination, "ffmpeg", lambda *args, **kwargs: None)

        with self.assertRaises(TrackDownloadFailed):
            invoke([started, failed], 1)
        for events, code in (([failed], 1), ([started, failed], 2),
                             ([started, dict(failed, job="other")], 1),
                             ([started, dict(failed, code="invalid_input")], 1),
                             ([dict(started, url=self.tracks[1]["url"]), failed], 1)):
            with self.subTest(events=events, code=code):
                with self.assertRaises(ValueError) as error:
                    invoke(events, code)
                self.assertNotIsInstance(error.exception, TrackDownloadFailed)

    @unittest.skipUnless(shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"), "FFmpeg unavailable")
    def test_explicit_download_failure_preserves_completed_and_not_attempted(self):
        tracks = [track("A", 1), track("B", 2), track("B", 3), track("C", 4)]
        plan = self.plan(tracks=tracks)
        calls = []
        fail = True

        def fixture(item, destination, ffmpeg, emit, **options):
            calls.append(item["url"])
            if fail and item["url"] == tracks[1]["url"]:
                raise TrackDownloadFailed("fixture")
            job = create_child_directory(destination, "spotdesk-probe-retry-" + str(len(calls)))
            path = job.root / "result.mp3"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                            "-c:a", "libmp3lame", str(path)], check=True)
            tags = ID3(path)
            tags.add(WOAS(url=item["url"]))
            tags.save(path)
            directories = {name: create_child_directory(job, name).identity
                           for name in ("home", "work", "temp")}
            return job, str(path), _file_snapshot(path.lstat()), directories

        with patch("spotdesk.playlist_worker.download_one", side_effect=fixture):
            status, events = self.invoke(operation="update", tracks=tracks, selected=[0, 1, 2, 3],
                                         authorized=True, **plan)
            self.assertNotEqual(status, 0)
            result = events[-1]
            self.assertEqual((result["code"], result["failed_index"], result["failed_url"],
                              result["completed"], result["skipped"], result["not_attempted"]),
                             ("playlist_download_failed", 1, tracks[1]["url"], 1, 0, 1))
            a = self.root / plan["entries"][0]["relative"]
            original = a.read_bytes()
            fresh = self.plan(tracks=tracks)
            self.assertEqual(result["scope_identity"], fresh["scope_identity"])
            self.assertEqual([e["state"] for e in fresh["entries"]],
                             ["existing", "missing", "missing", "missing"])
            fail = False
            status, events = self.invoke(operation="update", tracks=tracks, selected=[1],
                                         authorized=True, **fresh)
            self.assertEqual(status, 0, events)
            self.assertEqual(calls, [tracks[0]["url"], tracks[1]["url"], tracks[1]["url"]])
            self.assertEqual(a.read_bytes(), original)
            self.assertFalse((self.root / fresh["entries"][3]["relative"]).exists())

    def test_competing_process_blocks_mutation_and_death_releases_lock(self):
        plan = self.plan()
        script = ("import sys; from spotdesk.playlist_scope import playlist_mutation_lock\n"
                  "with playlist_mutation_lock(sys.argv[1]):\n"
                  " print('locked', flush=True)\n"
                  " sys.stdin.read()\n")
        process = subprocess.Popen([sys.executable, "-c", script, str(self.state)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE)
        try:
            self.assertEqual(process.stdout.readline().strip(), b"locked")
            with patch("spotdesk.playlist_worker.download_one") as download:
                status, events = self.invoke(operation="update", selected=[0],
                                             authorized=True, ffmpeg="ffmpeg", **plan)
                self.assertNotEqual(status, 0)
                self.assertEqual(events[-1]["code"], "playlist_busy")
                download.assert_not_called()
            self.assertEqual(list(self.root.iterdir()), [])
            with self.assertRaises(PlaylistBusy):
                with playlist_mutation_lock(self.state):
                    self.fail("Lock acquired twice across processes")
        finally:
            process.kill()
            process.communicate(timeout=10)
        with playlist_mutation_lock(self.state):
            self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual((self.state / ".mutation.lock").read_bytes(), b"")

    def test_invalid_lock_is_never_truncated(self):
        self.state.mkdir()
        lock = self.state / ".mutation.lock"
        lock.write_bytes(b"sentinel")
        with self.assertRaises(ValueError):
            with playlist_mutation_lock(self.state):
                self.fail("Unexpected lock accepted")
        self.assertEqual(lock.read_bytes(), b"sentinel")

    def test_invalid_rate_fails_before_mutation(self):
        with patch("spotdesk.playlist_worker.download_one") as download:
            status, events = self.invoke(layout={"audio_format": "flac"}, bitrate="320k")
            self.assertNotEqual(status, 0)
            self.assertEqual(events[-1]["event"], "error")
            download.assert_not_called()
        self.assertFalse(self.state.exists())
        self.assertEqual(list(self.root.iterdir()), [])

    @unittest.skipUnless(shutil.which("ffmpeg") or os.getenv("SPOTDESK_REQUIRE_FFMPEG"), "FFmpeg unavailable")
    def test_flac_update_reorder_export_preserves_mp3_scope(self):
        ffmpeg = self.payload["ffmpeg"]
        self.assertIsNotNone(ffmpeg)
        old_plan = self.plan()
        calls = []

        def fixture(track, destination, ffmpeg, emit, *, audio_format, bitrate):
            self.assertEqual((audio_format, bitrate), ("flac", "disable"))
            calls.append(track["url"])
            job = create_child_directory(destination, "spotdesk-probe-flac-" + str(len(calls)))
            path = job.root / "result.flac"
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                            "sine=frequency=440:duration=2", "-c:a", "flac", str(path)], check=True)
            tags = FLAC(path)
            tags["woas"] = track["url"]
            tags.save()
            directories = {name: create_child_directory(job, name).identity
                           for name in ("home", "work", "temp")}
            return job, str(path), _file_snapshot(path.lstat()), directories

        layout = {"audio_format": "flac"}
        with patch("spotdesk.playlist_worker.download_one", side_effect=fixture):
            plan = self.plan(layout=layout)
            self.assertNotEqual(plan["folder"], old_plan["folder"])
            status, events = self.invoke(operation="update", layout=layout, selected=[0, 1, 2],
                                         authorized=True, **plan)
            self.assertEqual(status, 0, events)
            self.assertEqual(events[-1]["completed"], 2)
            paths = [self.root / entry["relative"] for entry in plan["entries"]]
            original = [path.read_bytes() for path in paths]
            reordered = [self.tracks[1], self.tracks[0], self.tracks[1]]
            plan = self.plan(layout=layout, tracks=reordered)
            self.assertEqual([entry["state"] for entry in plan["entries"]], ["existing"] * 3)
            status, events = self.invoke(operation="update", layout=layout, tracks=reordered,
                                         selected=[0, 1, 2], authorized=True, **plan)
            self.assertEqual(status, 0, events)
            self.assertEqual(events[-1]["skipped"], 2)
            self.assertEqual(
                [(e["completed"], e["skipped"]) for e in events
                 if e["event"] == "playlist_progress" and "completed" in e],
                [(0, 0), (0, 1), (0, 1), (0, 2)],
            )
            status, events = self.invoke(operation="export", layout=layout, tracks=reordered,
                                         filename="FLAC.m3u8", **plan)
            self.assertEqual(status, 0, events)
            self.assertEqual(Path(events[-1]["path"]).read_text(encoding="utf-8").splitlines(),
                             ["#EXTM3U"] + ["./" + Path(e["relative"]).relative_to(plan["folder"]).as_posix()
                                           for e in plan["entries"]])
            self.assertEqual([path.read_bytes() for path in paths], original)
            self.assertEqual(len(calls), 2)
        self.assertEqual(self.plan(), old_plan)
