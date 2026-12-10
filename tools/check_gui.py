"""Offline UI interaction checks, in a separate QApplication process."""
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox
from spotdesk.window import MainWindow
from spotdesk.duplicates import _file_snapshot


def check():
    app = QApplication([])
    window = MainWindow()
    window.show()
    app.processEvents()
    assert not window.download_button.isEnabled()
    window.link.setText("not a Spotify URL")
    window.preview_button.click()
    assert "public Spotify" in window.status.text()
    assert window._mode is None
    url = "https://open.spotify.com/track/0123456789ABCDEFGHIJKL"
    window.link.setText(url)
    with patch.object(window._preview, "start") as start:
        window.preview_button.click()
        start.assert_called_once_with(url)
        assert not window.link.isEnabled()
        window._preview.finished.emit({
            "event": "preview", "tracks": [
                {"url": url, "title": "Synthetic track", "artists": ["Fixture"], "duration": 120},
                {"url": url, "title": "Other entry", "artists": ["Fixture", "Guest"],
                 "duration": None, "album": "Record", "album_artist": "Various Artists",
                 "track_number": 3},
            ], "unavailable_returned": 0,
        })
    assert window.table.rowCount() == 2
    assert not window.download_button.isEnabled()
    with tempfile.TemporaryDirectory() as root:
        window.destination.setText(root)
        window.authorized.setChecked(True)
        assert window.download_button.isEnabled()
        window.table.selectRow(1)
        assert not window.authorized.isChecked()
        window.authorized.setChecked(True)
        assert window.preset.findData("playlist") == -1
        assert window.path_preview.text().endswith("Fixture - Other entry.mp3")
        assert not window.advanced_options.isVisible()
        window.advanced_toggle.setChecked(True)
        assert window.advanced_options.isVisible()
        assert window.numbering.findData("playlist") == -1
        window.filename.setCurrentIndex(window.filename.findData("title"))
        assert window.path_preview.text().endswith("Other entry.mp3")
        window.filename.setCurrentIndex(window.filename.findData("number-artist-title"))
        window.numbering.setCurrentIndex(window.numbering.findData("album"))
        window.all_artists.setChecked(True)
        assert window.path_preview.text().endswith("03 - Fixture, Guest - Other entry.mp3")
        window.filename.setCurrentIndex(window.filename.findData("auto"))
        window.numbering.setCurrentIndex(window.numbering.findData("auto"))
        window.all_artists.setChecked(False)
        window.preset.setCurrentIndex(window.preset.findData("artist-album"))
        assert window.path_preview.text().endswith(str(Path("Various Artists", "Record", "03 - Other entry.mp3")))
        window.split_compilations.setChecked(True)
        assert window.path_preview.text().endswith(str(Path("Fixture", "Record", "03 - Other entry.mp3")))
        window.split_compilations.setChecked(False)
        assert not list(Path(root).iterdir())
        window.advanced_toggle.setChecked(False)
        window.preset.setCurrentIndex(window.preset.findData("artist"))
        expected = Path(root).resolve() / "Fixture" / "Other entry.mp3"
        assert window.path_preview.text().endswith(str(expected))
        assert not expected.parent.exists()
        expected.parent.mkdir()
        expected.write_bytes(b"sentinel")
        window.preset.setCurrentIndex(window.preset.findData("flat"))
        window.preset.setCurrentIndex(window.preset.findData("artist"))
        assert "Conflict:" in window.path_preview.text()
        assert not window.download_button.isEnabled()
        assert expected.read_bytes() == b"sentinel"
        assert window.verify_button.isEnabled()
        window.verify_button.click()
        assert "duration" in window.status.text()
        window._tracks[1]["duration"] = 120
        verified = {"event": "verified", "path": str(Path("Fixture", "Other entry.mp3")),
                    "snapshot": list(_file_snapshot(expected.lstat()))}
        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start_verification") as verify:
            window.verify_button.click()
            assert window._mode == "verify"
            assert verify.call_args.args[1] == Path("Fixture", "Other entry.mp3")
            assert verify.call_args.kwargs == {"audio_format": "mp3"}
            assert not window.download_button.isEnabled()
            assert not window.advanced_options.isEnabled()
            window._download.finished.emit({"event": "error", "code": "existing_unverified"})
            assert "could not be verified" in window.status.text()
            assert not window.open_button.isEnabled()
            window.verify_button.click()
            with patch.object(window._download, "cancel"):
                window.cancel_button.click()
            window._download.finished.emit(verified)
            assert "cancelled" in window.status.text()
            assert not window.open_button.isEnabled()
            window.verify_button.click()
            expected.write_bytes(b"changed")
            window._download.finished.emit(verified)
            assert "Could not confirm" in window.status.text()
            assert not window.open_button.isEnabled()
            expected.write_bytes(b"sentinel")
            verified["snapshot"] = list(_file_snapshot(expected.lstat()))
            window.verify_button.click()
            window._download.finished.emit(verified)
            assert window.status.text().startswith("Skipped:")
            assert window.open_button.isEnabled()
            assert not window.download_button.isEnabled()
        assert expected.read_bytes() == b"sentinel"
        expected.unlink()
        assert window.audio_format.currentData() == "mp3"
        assert window.bitrate.currentData() == "auto"
        window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
        assert window.path_preview.text().endswith(".flac")
        assert window.bitrate.currentData() == "disable"
        assert not window.bitrate.isEnabled()
        window.audio_format.setCurrentIndex(window.audio_format.findData("opus"))
        assert window.bitrate.isEnabled()
        assert window.bitrate.findData("320k") == -1
        window.authorized.setChecked(True)
        window.bitrate.setCurrentIndex(window.bitrate.findData("128k"))
        assert not window.authorized.isChecked()
        window.authorized.setChecked(True)
        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start") as start:
            window.download_button.click()
            assert start.call_args.kwargs == {"authorized": True, "audio_format": "opus", "bitrate": "128k"}
            assert not window.audio_format.isEnabled() and not window.bitrate.isEnabled()
            window._download.finished.emit({"event": "cancelled"})
        window.audio_format.setCurrentIndex(window.audio_format.findData("mp3"))
        assert window.bitrate.currentData() == "auto"
        window.authorized.setChecked(True)
        window.preset.setCurrentIndex(window.preset.findData("flat"))
        window.preset.setCurrentIndex(window.preset.findData("artist"))
        assert window.download_button.isEnabled()
        with patch("spotdesk.window.shutil.which", return_value=None):
            window.download_button.click()
            assert "FFmpeg" in window.status.text()
        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start") as start:
            window.download_button.click()
            from spotdesk.publication import Destination
            start.assert_called_once_with(url, Destination.capture(root), "ffmpeg", authorized=True,
                                          audio_format="mp3", bitrate="auto")
            assert not window.preview_button.isEnabled()
            assert not window.advanced_toggle.isEnabled()
            assert not window.advanced_options.isEnabled()
            window._download.event.emit({"event": "stage", "stage": "converting"})
            assert window.status.text() == "Converting audio"
            window._download.finished.emit({"event": "cancelled"})
            assert window.status.text() == "Operation cancelled."
            assert not window.authorized.isChecked()

        def mock_completed_job(name, audio_format="mp3"):
            job = Path(root).resolve() / ("spotdesk-probe-" + name)
            job.mkdir()
            source = job / ("result." + audio_format)
            source.write_bytes(b"fixture (worker verification mocked)")
            from spotdesk.publication import Destination

            identity = list(Destination.capture(job).identity)
            window._download.event.emit({"event": "started", "job": str(job), "job_identity": identity})
            return source, {"event": "completed", "job": str(job), "path": str(source),
                            "job_identity": identity, "snapshot": list(_file_snapshot(source.lstat()))}

        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start"):
            # A late successful event after cancellation must never publish.
            window.authorized.setChecked(True)
            window.download_button.click()
            source, result = mock_completed_job("cancel")
            with patch.object(window._download, "cancel"):
                window.cancel_button.click()
            window._download.finished.emit(result)
            assert "cancelled" in window.status.text()
            assert source.is_file() and not expected.exists()

            # Publish only on successful terminal completion.
            window.authorized.setChecked(True)
            window.download_button.click()
            source, result = mock_completed_job("success")
            assert not expected.exists()
            window._download.finished.emit(result)
            assert window.status.text().startswith("Completed:")
            assert expected.read_bytes() == b"fixture (worker verification mocked)"
            assert not source.exists()
            assert window.open_button.isEnabled()
            assert not window.download_button.isEnabled()

            # A destination that appears during download must survive.
            window.preset.setCurrentIndex(window.preset.findData("flat"))
            window.authorized.setChecked(True)
            window.download_button.click()
            source, result = mock_completed_job("conflict")
            late = Path(root).resolve() / "Fixture - Other entry.mp3"
            late.write_bytes(b"late sentinel")
            window._download.finished.emit(result)
            assert "Destination conflict" in window.status.text()
            assert late.read_bytes() == b"late sentinel"
            assert source.is_file()
            assert not window.open_button.isEnabled()
    window.link.setText(url + "?si=changed")
    assert window.table.rowCount() == 0
    assert not window.download_button.isEnabled()
    playlist = url.replace("/track/", "/playlist/")
    window.link.setText(playlist)
    with patch.object(window._preview, "start"):
        window.preview_button.click()
        window._preview.finished.emit({
            "event": "preview", "tracks": [
                {"url": url, "title": "Synthetic track", "artists": ["Fixture"],
                 "list_name": "Mix", "list_position": 7},
            ], "unavailable_returned": 0,
        })
    with tempfile.TemporaryDirectory() as root:
        window.destination.setText(root)
        window._playlist_state_dir = Path(root) / "state"
        assert window.preset.findData("playlist") != -1
        assert window.numbering.findData("playlist") != -1
        assert not window.download_button.isEnabled()
        assert window.playlist_plan_button.isEnabled()
        window.numbering.setCurrentIndex(window.numbering.findData("playlist"))
        window.filename.setCurrentIndex(window.filename.findData("number-title"))
        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start_playlist") as start:
            window.playlist_plan_button.click()
            assert window._mode == "playlist"
            payload = start.call_args.args[0]
            assert payload["operation"] == "plan"
            assert payload["layout"]["numbering"] == "playlist"
            assert payload["layout"]["filename"] == "number-title"
            assert payload["layout"]["audio_format"] == "mp3" and payload["bitrate"] == "auto"
            folder = "SpotDesk-fixture"
            window._download.event.emit({"event": "playlist_scope", "folder": folder, "identity": None})
            window._download.event.emit({"event": "playlist_entry", "index": 0, "url": url,
                                         "relative": folder + "/07 - Synthetic track.mp3",
                                         "state": "missing", "conflict": None})
            window._download.finished.emit({"event": "playlist_done", "operation": "plan", "count": 1})
            assert "1 missing" in window.path_preview.text()
            assert window.table.item(0, 4).text() == "Missing"
            assert not window.download_button.isEnabled()
            assert not window.playlist_export_button.isEnabled()
            window.authorized.setChecked(True)
            assert window.download_button.isEnabled()
            with patch("spotdesk.window.monotonic", return_value=100):
                window.download_button.click()
            assert start.call_args.args[0]["operation"] == "update"
            assert start.call_args.args[0]["selected"] == [0]
            assert not window.playlist_plan_button.isEnabled()
            assert window.progress.maximum() == 1 and window.progress.value() == 0
            assert window.elapsed.text() == "Elapsed: 0:00:00"
            with patch("spotdesk.window.monotonic", return_value=165):
                window._update_elapsed()
            assert window.elapsed.text() == "Elapsed: 0:01:05"
            window._download.event.emit({"event": "playlist_progress", "index": 0,
                                         "completed": 0, "skipped": 0})
            assert window.progress.value() == 0
            window._download.event.emit({"event": "playlist_progress", "index": 0,
                                         "completed": 1, "skipped": 0})
            assert window.progress.value() == 1
            with patch.object(window._download, "cancel"):
                window.cancel_button.click()
            with patch("spotdesk.window.monotonic", return_value=166):
                window._download.finished.emit({"event": "playlist_done", "operation": "update",
                                                "completed": 1, "skipped": 0, "path": str(Path(root) / folder)})
            assert "cancelled" in window.status.text()
            assert window.elapsed.text() == "Elapsed: 0:01:06"
            assert not window._elapsed_timer.isActive()
            assert not window.download_button.isEnabled()
            assert not window.open_button.isEnabled()
            assert not list(Path(root).iterdir())

            window.playlist_plan_button.click()
            window._download.event.emit({"event": "playlist_scope", "folder": folder, "identity": [1, 2]})
            window._download.event.emit({"event": "playlist_entry", "index": 0, "url": url,
                                         "relative": folder + "/07 - Synthetic track.mp3",
                                         "state": "existing", "conflict": None})
            window._download.finished.emit({"event": "playlist_done", "operation": "plan", "count": 1})
            assert window.playlist_export_button.isEnabled()
            window.authorized.setChecked(True)
            window.download_button.click()
            assert window.progress.maximum() == 1
            with patch.object(window._download, "cancel") as cancel:
                window._download.event.emit({"event": "playlist_progress", "index": 0,
                                             "completed": 0, "skipped": 2})
                cancel.assert_called_once()
            assert window.progress.value() == 0
            window._download.finished.emit({"event": "cancelled"})
            assert "Invalid playlist response" in window.status.text()
            assert not window.playlist_export_button.isEnabled()
            window.playlist_plan_button.click()
            window._download.event.emit({"event": "playlist_scope", "folder": folder, "identity": [1, 2]})
            window._download.event.emit({"event": "playlist_entry", "index": 0, "url": url,
                                         "relative": folder + "/07 - Synthetic track.mp3",
                                         "state": "existing", "conflict": None})
            window._download.finished.emit({"event": "playlist_done", "operation": "plan", "count": 1})
            assert window.playlist_export_button.isEnabled()
            with patch("spotdesk.window.QInputDialog.getText", return_value=("Mix.m3u8", True)):
                window.playlist_export_button.click()
            assert start.call_args.args[0]["operation"] == "export"
            assert start.call_args.args[0]["filename"] == "Mix.m3u8"
            window._download.finished.emit({"event": "error", "code": "playlist_conflict"})
            assert "conflict" in window.status.text()
            assert not window.playlist_export_button.isEnabled()
            window.playlist_plan_button.click()
            window._download.event.emit({"event": "playlist_scope", "folder": folder, "identity": None})
            window._download.event.emit({"event": "playlist_entry", "index": 0, "url": url,
                                         "relative": folder + "/07 - Synthetic track.mp3",
                                         "state": "missing", "conflict": None})
            window._download.finished.emit({"event": "playlist_done", "operation": "plan", "count": 1})
            window.authorized.setChecked(True)
            window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
            assert not window.authorized.isChecked()
            assert not window.download_button.isEnabled()
            assert window._playlist_payload is None
            window.playlist_plan_button.click()
            assert start.call_args.args[0]["layout"]["audio_format"] == "flac"
            assert start.call_args.args[0]["bitrate"] == "disable"
            window._download.event.emit({"event": "playlist_scope", "folder": folder, "identity": None})
            window._download.event.emit({"event": "playlist_entry", "index": 0, "url": url,
                                         "relative": folder + "/07 - Synthetic track.flac",
                                         "state": "missing", "conflict": None})
            window._download.finished.emit({"event": "playlist_done", "operation": "plan", "count": 1})
            assert window._playlist_entries[0]["relative"].endswith(".flac")
            window.audio_format.setCurrentIndex(window.audio_format.findData("mp3"))
            assert window._playlist_payload is None
        window.link.setText(url)
        assert window.numbering.findData("playlist") == -1
        assert window.numbering.currentData() == "auto"
    # Queue confirmations must survive a different preview and format.
    from spotdesk.publication import Destination
    with tempfile.TemporaryDirectory() as root:
        window.destination.setText(root)
        def preview_track(link, title):
            window.link.setText(link)
            with patch.object(window._preview, "start"):
                window.preview_button.click()
                window._preview.finished.emit({"event": "preview", "tracks": [
                    {"url": link, "title": title, "artists": ["Fixture"], "duration": 2}
                ], "unavailable_returned": 0})
        second_url = url.replace("0123456789ABCDEFGHIJKL", "ABCDEFGHIJKLMNOPQRSTUV")
        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start") as start:
            preview_track(url, "Queue A")
            window.authorized.setChecked(True)
            window.enqueue_button.click()
            assert not window.authorized.isChecked() and not start.called
            first = window._queue.pending[0]
            preview_track(second_url, "Queue B")
            window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
            window.authorized.setChecked(True)
            window.enqueue_button.click()
            assert len(window._queue.pending) == 2 and not start.called
            assert not window.download_button.isEnabled()
            window.queue_start_button.click()
            assert window._queue.active is first
            start.assert_called_once_with(url, Destination.capture(root), "ffmpeg",
                                          authorized=True, audio_format="mp3", bitrate="auto")
            with patch.object(window._download, "cancel"):
                window.cancel_button.click()
            window._download.finished.emit({"event": "cancelled"})
            app.processEvents()
            assert start.call_count == 1 and window._queue.paused
            assert len(window._queue.pending) == 1
            window.queue_start_button.click()
            assert start.call_count == 2
            assert start.call_args.args[0] == second_url
            assert start.call_args.kwargs["audio_format"] == "flac"
            window._download.finished.emit({"event": "error", "code": "download_failed"})
            assert window._queue.paused and not window._queue.pending
            assert window.queue_retry_button.isEnabled()
            retry_path = Path(root) / window._retry_job.payload()["relative"]
            # Another job can be staged, but retrying B must not run it.
            preview_track(url, "Queue waiting")
            window.authorized.setChecked(True)
            window.enqueue_button.click()
            waiting = window._queue.pending[0]
            with patch("spotdesk.window.QMessageBox.question",
                       return_value=QMessageBox.StandardButton.No):
                window.queue_retry_button.click()
            assert start.call_count == 2
            with patch("spotdesk.window.QMessageBox.question",
                       return_value=QMessageBox.StandardButton.Yes):
                window.queue_retry_button.click()
            assert start.call_count == 3
            assert start.call_args.args[0] == second_url
            assert start.call_args.kwargs["audio_format"] == "flac"
            source, result = mock_completed_job("retry", "flac")
            window._download.finished.emit(result)
            app.processEvents()
            assert retry_path.read_bytes() == b"fixture (worker verification mocked)"
            assert not source.exists()
            assert not window.queue_retry_button.isEnabled()
            assert start.call_count == 3 and window._queue.paused
            assert window._queue.pending == (waiting,)
            window.queue_clear_button.click()
            # A path that appeared after confirmation must never start.
            preview_track(url, "Queue collision")
            window.audio_format.setCurrentIndex(window.audio_format.findData("mp3"))
            window.authorized.setChecked(True)
            window.enqueue_button.click()
            job = window._queue.pending[0]
            target = Path(root) / job.payload()["relative"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"keep")
            window.queue_start_button.click()
            assert start.call_count == 3 and window._queue.paused
            assert target.read_bytes() == b"keep"
            assert "changed" in window.status.text()

            # An uncertain termination permanently blocks protected operations
            # in this window. Run last; do not reset the production safety latch.
            preview_track(url, "Queue termination")
            window.authorized.setChecked(True)
            window.enqueue_button.click()
            preview_track(second_url, "Queue remaining")
            window.authorized.setChecked(True)
            window.enqueue_button.click()
            window.queue_start_button.click()
            assert start.call_count == 4
            with patch.object(window._download, "cancel"):
                window.cancel_button.click()
            window._download.finished.emit({"event": "error", "code": "termination_failed"})
            app.processEvents()
            assert "Could not confirm process termination" in window.status.text()
            assert window._queue_blocked and window._queue.paused
            assert len(window._queue.pending) == 1
            assert not window.queue_start_button.isEnabled()
            assert not window.queue_retry_button.isEnabled()
            window.authorized.setChecked(True)
            assert not window.download_button.isEnabled()
            assert not window.enqueue_button.isEnabled()
            window._resume_queue()
            window._start_download()
            assert start.call_count == 4 and window._download is None
            window.queue_clear_button.click()
            assert not window._queue.pending
            assert target.read_bytes() == b"keep"
    window.close()
    print("GUI flow checks passed (mocked network and download)")


if __name__ == "__main__":
    check()
