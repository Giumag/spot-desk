"""Native GUI through guarded batch worker and real upstream loopback audio.

Only metadata retrieval and source matching are fixtures. All GUI actions,
IPC, native publication, audio verification, association and export are real.
"""
import functools
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from spotdesk.audio import read_audio, source_url

from spotdesk.download_process import DownloadProcess
from spotdesk.window import MainWindow
from spotdesk.local_state import LocalState
from tools.check_download import FixtureHandler, generate_audio

PLAYLIST = "https://open.spotify.com/playlist/" + "P" * 22


def track(letter, position):
    return {"url": "https://open.spotify.com/track/" + letter * 22, "title": letter,
            "artists": ["Fixture"], "album": "Diagnostic", "album_artist": "Fixture",
            "duration": 2, "list_name": "Mix", "list_position": position}


def check(root, source):
    app = QApplication([])
    state = LocalState(QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat))
    window = MainWindow(state)
    window._playlist_state_dir = root / "state"
    destination = root / "music"
    destination.mkdir()
    window.destination.setText(str(destination))
    window.show()

    class FixtureProcess(DownloadProcess):
        def _playlist_command(self):
            return sys.executable, ["-m", "tools.playlist_gui_fixture", source]

        def _command(self, url, destination, ffmpeg, audio_format, bitrate):
            program, args = super()._command(url, destination, ffmpeg, audio_format, bitrate)
            assert args[:2] == ["-m", "spotdesk.download_probe"]
            return program, ["-m", "tools.playlist_gui_fixture", "--child", source, *args[2:]]

    def preview(tracks):
        window.link.setText(PLAYLIST)
        with patch.object(window._preview, "start"):
            window.preview_button.click()
            window._preview.finished.emit(dict(event="preview", tracks=tracks, unavailable_returned=0))

    def action(button, expected, *, event="playlist_done"):
        if button is None:
            # Await the real coalescing timer, not a click on the refresh action.
            assert window._playlist_analysis_pending and window._playlist_analysis_timer.isActive()
            loop = QEventLoop()
            poll = QTimer()
            poll.setInterval(10)
            poll.timeout.connect(lambda: loop.quit() if window._mode == "playlist" else None)
            deadline = QTimer()
            deadline.setSingleShot(True)
            deadline.timeout.connect(loop.quit)
            poll.start()
            deadline.start(5000)
            loop.exec()
            poll.stop()
            deadline.stop()
            assert window._mode == "playlist" and window._playlist_operation == "plan"
        else:
            assert button.isEnabled(), (button.text(), window.status.text())
            button.click()
        controller = window._download
        assert controller is not None, window.status.text()
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        results = []
        controller.finished.connect(lambda result: (results.append(result), loop.quit()))
        timer.start(120000)
        loop.exec()
        timer.stop()
        if not results:
            controller.cancel()
            controller._process.waitForFinished(10000)
            raise RuntimeError("Playlist GUI operation timed out")
        assert results[0]["event"] == event, (results, window.status.text())
        if event == "playlist_done":
            assert results[0]["operation"] == expected
        assert window._mode is None
        return results[0]

    try:
        with patch("spotdesk.window.DownloadProcess", FixtureProcess):
            a, b = track("A", 1), track("B", 2)
            preview([a, b, track("A", 3)])
            action(None, "plan")
            assert [e["state"] for e in window._playlist_entries] == ["missing"] * 3
            assert not list(destination.iterdir())
            a_path = destination / window._playlist_entries[0]["relative"]
            b_path = destination / window._playlist_entries[1]["relative"]
            window.table.clearSelection()
            window.table.selectRow(0)
            result = action(window.download_button, "update")
            assert result["completed"] == 1 and result["skipped"] == 0
            assert a_path.is_file() and not b_path.exists()
            original = a_path.read_bytes()
            action(None, "plan")
            assert [e["state"] for e in window._playlist_entries] == ["existing", "missing", "existing"]
            window.table.selectAll()
            result = action(window.download_button, "update")
            assert (result["completed"], result["skipped"]) == (1, 1)
            assert a_path.read_bytes() == original
            for path, item in ((a_path, a), (b_path, b)):
                with path.open("rb") as stream:
                    assert source_url(read_audio(stream, "mp3"), "mp3") == item["url"]
            # Reorder and repeat, without moving or replacing any audio.
            preview([track("B", 1), track("A", 2), track("B", 3)])
            action(window.playlist_plan_button, "plan")
            assert [e["state"] for e in window._playlist_entries] == ["existing"] * 3
            with patch("spotdesk.window.QInputDialog.getText", return_value=("Mix.m3u8", True)):
                result = action(window.playlist_export_button, "export")
            playlist = Path(result["path"])
            assert playlist.read_text(encoding="utf-8").splitlines() == [
                "#EXTM3U", "./" + b_path.relative_to(playlist.parent).as_posix(),
                "./" + a_path.relative_to(playlist.parent).as_posix(),
                "./" + b_path.relative_to(playlist.parent).as_posix()]
            assert a_path.read_bytes() == original
            print("PASS: real guarded GUI playlist selection, missing-only upstream loopback "
                  "download, verified skip, reorder/repeat and native M3U8 export.", flush=True)
            window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
            assert not window.download_button.isEnabled()
            assert not window.playlist_export_button.isEnabled()
            action(None, "plan")
            assert [e["state"] for e in window._playlist_entries] == ["missing"] * 3
            flac_path = destination / window._playlist_entries[0]["relative"]
            assert flac_path.suffix == ".flac" and flac_path.parent != b_path.parent
            window.table.clearSelection()
            window.table.selectRow(0)
            result = action(window.download_button, "update")
            assert result["completed"] == 1
            with flac_path.open("rb") as stream:
                assert source_url(read_audio(stream, "flac"), "flac") == b["url"]
            action(window.playlist_plan_button, "plan")
            assert [e["state"] for e in window._playlist_entries] == ["existing", "missing", "existing"]
            window.audio_format.setCurrentIndex(window.audio_format.findData("mp3"))
            action(window.playlist_plan_button, "plan")
            assert [e["state"] for e in window._playlist_entries] == ["existing"] * 3
            assert a_path.read_bytes() == original
            print("PASS: GUI format selection, real FLAC download and independent legacy MP3 scope.", flush=True)

            # A single track exercises the other guarded command, actual native
            # publication in the window, and the protected duplicate worker.
            single = track("C", 1)
            window.link.setText(single["url"])
            with patch.object(window._preview, "start"):
                window.preview_button.click()
                window._preview.finished.emit(dict(event="preview", tracks=[single],
                                                    unavailable_returned=0))
            window.audio_format.setCurrentIndex(window.audio_format.findData("m4a"))
            window.bitrate.setCurrentIndex(window.bitrate.findData("192k"))
            plan = window._update_path_preview()
            assert plan is not None and plan[1].conflict is None
            final = plan[0] / plan[1].relative
            assert final.suffix == ".m4a" and not final.exists()
            action(window.download_button, None, event="completed")
            assert final.is_file() and window.status.text().startswith("Completed:")
            assert window.activity.tracks.item(0).text().endswith("Completed")
            assert window.open_button.isEnabled()
            window.activity.details.setChecked(True)
            window.activity.tracks.setCurrentRow(0)
            assert window.activity.open_file.isEnabled()
            with patch("spotdesk.activity.QDesktopServices.openUrl", return_value=True) as opened:
                window.activity.open_file.click()
                assert Path(opened.call_args.args[0].toLocalFile()) == final
                window.activity.open_folder.click()
                assert Path(opened.call_args.args[0].toLocalFile()) == final.parent
            window.activity.details.setChecked(False)
            with final.open("rb") as stream:
                audio = read_audio(stream, "m4a")
                assert source_url(audio, "m4a") == single["url"]
            original_single = final.read_bytes()
            action(window.verify_button, None, event="verified")
            assert window.status.text().startswith("Skipped:")
            assert window.activity.tracks.item(0).text().endswith("Verified and skipped")
            assert final.read_bytes() == original_single
            print("PASS: GUI single-track M4A download, native publication and protected duplicate verification.", flush=True)

            # Start a confirmed playlist update, then preview and enqueue a
            # single track during that operation. The playlist retains its scope.
            preview([track("B", 1), track("A", 2), track("B", 3)])
            window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
            action(window.playlist_plan_button, "plan")
            assert [e["state"] for e in window._playlist_entries] == ["existing", "missing", "existing"]
            queued_flac = destination / window._playlist_entries[1]["relative"]
            window.table.clearSelection()
            window.table.selectRow(1)
            window.enqueue_button.click()
            playlist_job = window._queue.pending[0]
            window.queue_start_button.click()
            assert window._queue.active is playlist_job and window._mode == "playlist"
            active = window._download
            clock = window._activity_started
            queued_single = track("D", 1)
            window.link.setText(queued_single["url"])
            with patch.object(window._preview, "start"):
                window.preview_button.click()
                window._preview.finished.emit(dict(event="preview", tracks=[queued_single],
                                                    unavailable_returned=0))
            window.audio_format.setCurrentIndex(window.audio_format.findData("m4a"))
            plan = window._update_path_preview()
            queued_m4a = plan[0] / plan[1].relative
            window.enqueue_button.click()
            assert len(window._queue.pending) == 1 and not window._queue.paused
            assert window._queue.active is playlist_job and window._download is active
            assert window._activity_started == clock
            assert not queued_m4a.exists()
            loop = QEventLoop()
            timer = QTimer()
            timer.setInterval(50)

            def observe():
                if window._mode is None and (window._queue.paused or not window._queue.pending):
                    loop.quit()

            timer.timeout.connect(observe)
            deadline = QTimer()
            deadline.setSingleShot(True)
            deadline.timeout.connect(loop.quit)
            # Exercise real guarded workers with the window hidden. Only the
            # unavailable offscreen system tray/notification is simulated.
            with patch("spotdesk.window.QSystemTrayIcon.isSystemTrayAvailable", return_value=True), \
                    patch("spotdesk.window.QSystemTrayIcon.supportsMessages", return_value=True), \
                    patch("spotdesk.window.QSystemTrayIcon.showMessage") as notify:
                window.close()
                assert window._background and not window.isVisible()
                assert window._download is active and window._queue.active is playlist_job
                timer.start()
                deadline.start(120000)
                loop.exec()
                timer.stop()
                deadline.stop()
                assert window._mode is None and not window._queue.pending and not window._queue.paused, window.status.text()
                assert window._background and not window.isVisible()
                assert window._background_exit.isActive()
                notify.assert_called_once()
                window._restore_from_tray()
                assert window.isVisible() and not window._background_exit.isActive()
            print("PASS: real queued workers completed with window hidden; final notification simulated.", flush=True)
            for path, fmt, item in ((queued_flac, "flac", a), (queued_m4a, "m4a", queued_single)):
                with path.open("rb") as stream:
                    assert source_url(read_audio(stream, fmt), fmt) == item["url"]
            assert a_path.read_bytes() == original and final.read_bytes() == original_single
            print("PASS: live enqueue during real playlist update, distinct immutable formats and safe publication.", flush=True)

            # Album selection must be planned as a batch, but execute through
            # the same guarded single-track worker and publish each track once.
            album_tracks = [dict(track(letter, index), track_number=index)
                            for index, letter in enumerate(("E", "F"), 1)]
            window.link.setText(PLAYLIST.replace("/playlist/", "/album/"))
            with patch.object(window._preview, "start"):
                window.preview_button.click()
                window._preview.finished.emit(dict(event="preview", tracks=album_tracks,
                                                    unavailable_returned=0))
            window.audio_format.setCurrentIndex(window.audio_format.findData("mp3"))
            assert window._selected_rows() == [0, 1]
            planned_root, selected, plans = window._selection_plan()
            assert selected == album_tracks and all(not plan.conflict for plan in plans)
            paths = [planned_root / plan.relative for plan in plans]
            assert not any(path.exists() for path in paths)
            window.download_button.click()
            assert window._queue.active is not None and len(window._queue.pending) == 1
            timer.start()
            deadline.start(120000)
            loop.exec()
            timer.stop()
            deadline.stop()
            assert window._mode is None and not window._queue.pending and not window._queue.paused, window.status.text()
            for path, item in zip(paths, album_tracks):
                with path.open("rb") as stream:
                    assert source_url(read_audio(stream, "mp3"), "mp3") == item["url"]
            assert a_path.read_bytes() == original and final.read_bytes() == original_single
            print("PASS: real album selection, joint paths and sequential guarded downloads.", flush=True)

            # Fail a real guarded child before publication. A fresh protected
            # analysis and explicit consent must retry just H, not G or I.
            retry_tracks = [track("G", 1), track("H", 2), track("H", 3), track("I", 4)]
            preview(retry_tracks)
            action(window.playlist_plan_button, "plan")
            retry_paths = [destination / entry["relative"] for entry in window._playlist_entries]
            with patch.dict("os.environ", {"SPOTDESK_FIXTURE_FAIL_URL": retry_tracks[1]["url"]}):
                failure = action(window.download_button, "update", event="error")
            assert failure["code"] == "playlist_download_failed", failure
            assert (failure["completed"], failure["skipped"], failure["not_attempted"]) == (1, 0, 1)
            assert failure["failed_url"] == retry_tracks[1]["url"]
            assert window.activity.tracks.count() == 3
            assert window.activity.tracks.item(0).text().endswith("Completed")
            assert window.activity.tracks.item(1).text().endswith("Failed before publication")
            assert window.activity.tracks.item(2).text().endswith("Not attempted")
            window.activity.details.setChecked(True)
            window.activity.tracks.setCurrentRow(0)
            assert window.activity.open_file.isEnabled()
            with patch("spotdesk.activity.QDesktopServices.openUrl", return_value=True) as opened:
                window.activity.open_file.click()
                assert Path(opened.call_args.args[0].toLocalFile()) == retry_paths[0]
            for row in (1, 2):
                window.activity.tracks.setCurrentRow(row)
                assert not window.activity.open_file.isEnabled()
            window.activity.details.setChecked(False)
            first_bytes = retry_paths[0].read_bytes()
            assert not retry_paths[1].exists() and not retry_paths[3].exists()
            assert not window.playlist_retry_button.isEnabled()
            action(window.playlist_plan_button, "plan")
            assert [e["state"] for e in window._playlist_entries] == ["existing", "missing", "missing", "missing"]
            assert window.playlist_retry_button.isEnabled()
            with patch("spotdesk.window.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
                window.playlist_retry_button.click()
            assert window._mode is None and not retry_paths[1].exists()
            with patch("spotdesk.window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
                result = action(window.playlist_retry_button, "update")
            assert (result["completed"], result["skipped"]) == (1, 0)
            assert window.activity.tracks.count() == 1
            assert window.activity.tracks.item(0).text().endswith("Completed")
            assert retry_paths[0].read_bytes() == first_bytes
            assert not retry_paths[3].exists() and window._queue.paused
            with retry_paths[1].open("rb") as stream:
                assert source_url(read_audio(stream, "mp3"), "mp3") == retry_tracks[1]["url"]
            assert a_path.read_bytes() == original and final.read_bytes() == original_single
            history = state.history()
            assert history[0]["outcome"] == "completed" and history[0]["counts"]["Completed"] == 1
            assert history[1]["outcome"] == "failed"
            assert history[1]["counts"]["Completed"] == 1
            assert history[1]["counts"]["Failed before publication"] == 1
            assert history[1]["counts"]["Not attempted"] == 1
            assert any(row["outcome"] == "skipped" for row in history)
            with patch("spotdesk.window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
                window._clear_history()
            assert state.history() == [] and retry_paths[0].read_bytes() == first_bytes
            print("PASS: persisted real terminal outcomes and cleared only local history.", flush=True)
            print("PASS: selective playlist retry after explicit guarded child failure, preserved completed and not-attempted tracks.", flush=True)
    finally:
        if window._mode is not None:
            window._cancel()
            if window._download is not None:
                window._download._process.waitForFinished(10000)
        window.close()


def main():
    with tempfile.TemporaryDirectory(prefix="spotdesk-playlist-gui-") as directory:
        root = Path(directory).resolve()
        generate_audio(root / "tone.wav")
        handler = functools.partial(FixtureHandler, directory=str(root))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            server.audio_requested = False
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                check(root, f"http://127.0.0.1:{server.server_port}/tone.wav")
                assert server.audio_requested
            finally:
                server.shutdown()
                thread.join(timeout=10)


if __name__ == "__main__":
    main()
