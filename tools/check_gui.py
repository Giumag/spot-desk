"""Offline UI interaction checks, in a separate QApplication process."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox
from spotdesk.window import MainWindow
from spotdesk.duplicates import _file_snapshot


def check():
    app = QApplication([])
    from spotdesk.appearance import configure_appearance
    configure_appearance(app)
    window = MainWindow()
    window.show()
    app.processEvents()
    for size in (16, 32, 128):
        assert not window.windowIcon().pixmap(size, size).isNull()
    assert window.tabs.count() == 3
    assert window.tabs.currentWidget() is window.download_tab
    assert not hasattr(window, "authorized")
    assert window.preview_stack.currentWidget() is window.empty_preview
    assert window.download_actions.isVisible()
    assert window.download_button.isVisible() and window.enqueue_button.isVisible()
    assert window.download_actions.isAncestorOf(window.download_button)
    assert not window.download_scroll.isAncestorOf(window.download_button)
    assert not window.download_scroll.isAncestorOf(window.path_preview)
    window.tabs.setCurrentWidget(window.activity_scroll)
    assert not window.download_actions.isVisible() and window.empty_activity.isVisible()
    assert window.activity_scroll.isAncestorOf(window.operation_controls)
    window.tabs.setCurrentWidget(window.download_tab)
    assert window.download_actions.isVisible()
    assert not window.activity_scroll.isAncestorOf(window.operation_controls)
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
    from spotdesk.artwork import MAX_BYTES, artwork_request, thumbnail
    from PySide6.QtNetwork import QNetworkRequest
    url_cover = "https://i.scdn.co/image/" + "a" * 40
    request = artwork_request(url_cover)
    attr = QNetworkRequest.Attribute
    assert request.url().toString() == url_cover
    assert request.attribute(attr.RedirectPolicyAttribute) == QNetworkRequest.RedirectPolicy.ManualRedirectPolicy
    assert request.attribute(attr.CookieLoadControlAttribute) == QNetworkRequest.LoadControl.Manual
    assert request.attribute(attr.CookieSaveControlAttribute) == QNetworkRequest.LoadControl.Manual
    assert request.attribute(attr.AuthenticationReuseAttribute) == QNetworkRequest.LoadControl.Manual
    try:
        artwork_request("https://example.org/cover.png")
    except ValueError:
        pass
    else:
        raise AssertionError("Unapproved artwork URL accepted")
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    from PySide6.QtGui import QImage
    image = QImage(64, 64, QImage.Format.Format_RGB32)
    image.fill(0xff336699)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    data = bytes(buffer.data())
    assert thumbnail(data, b"image/png").size().width() == 64
    assert thumbnail(data, b"text/html") is None
    assert thumbnail(b"x" * (MAX_BYTES + 1), b"image/png") is None
    assert thumbnail(b"broken", b"image/jpeg") is None
    assert window.preview_stack.currentWidget() is window.table
    assert window._download is None and not window._queue.pending
    with tempfile.TemporaryDirectory() as root:
        window.destination.setText(root)
        assert window.download_button.isEnabled()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from spotdesk.window import SELECTION_COLUMN
        app.processEvents()
        check = window.table.item(0, SELECTION_COLUMN)
        pos = window.table.visualItemRect(check).center()
        QTest.mouseClick(window.table.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        assert not window._selected_rows() and not window.download_button.isEnabled()
        QTest.mouseClick(window.table.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        assert window._selected_rows() == [0] and window.download_button.isEnabled()
        window.table.clearSelection()
        window.table.selectRow(1)
        assert window.download_button.isEnabled()
        assert window._download is None and not window._queue.pending
        assert window.preset.findData("playlist") == -1
        assert window.path_preview.toPlainText().endswith("Fixture - Other entry.mp3")
        assert window.options_panel.isHidden()
        assert not window.advanced_options.isVisible()
        window.options_toggle.click()
        window.advanced_toggle.setChecked(True)
        assert window.advanced_options.isVisible()
        assert window.numbering.findData("playlist") == -1
        window.filename.setCurrentIndex(window.filename.findData("title"))
        assert window.path_preview.toPlainText().endswith("Other entry.mp3")
        window.filename.setCurrentIndex(window.filename.findData("number-artist-title"))
        window.numbering.setCurrentIndex(window.numbering.findData("album"))
        window.all_artists.setChecked(True)
        assert window.path_preview.toPlainText().endswith("03 - Fixture, Guest - Other entry.mp3")
        window.filename.setCurrentIndex(window.filename.findData("auto"))
        window.numbering.setCurrentIndex(window.numbering.findData("auto"))
        window.all_artists.setChecked(False)
        window.preset.setCurrentIndex(window.preset.findData("artist-album"))
        assert window.path_preview.toPlainText().endswith(str(Path("Various Artists", "Record", "03 - Other entry.mp3")))
        window.split_compilations.setChecked(True)
        assert window.path_preview.toPlainText().endswith(str(Path("Fixture", "Record", "03 - Other entry.mp3")))
        window.split_compilations.setChecked(False)
        assert not list(Path(root).iterdir())
        window.advanced_toggle.setChecked(False)
        window.preset.setCurrentIndex(window.preset.findData("artist"))
        expected = Path(root).resolve() / "Fixture" / "Other entry.mp3"
        assert window.path_preview.toPlainText().endswith(str(expected))
        assert not expected.parent.exists()
        expected.parent.mkdir()
        expected.write_bytes(b"sentinel")
        window.preset.setCurrentIndex(window.preset.findData("flat"))
        window.preset.setCurrentIndex(window.preset.findData("artist"))
        assert "Conflict:" in window.path_preview.toPlainText()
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
            window.activity.details.setChecked(True)
            assert window.activity.log.isHidden()
            assert not window.activity.open_actions.isHidden()
            window.activity.log_toggle.setChecked(True)
            assert not window.activity.log.isHidden()
            window.activity.log_toggle.setChecked(False)
            window.activity.tracks.setCurrentRow(0)
            assert window.activity.open_file.isEnabled()
            with patch("spotdesk.activity.QDesktopServices.openUrl", return_value=True) as opened:
                window.activity.open_file.click()
                assert Path(opened.call_args.args[0].toLocalFile()) == expected
                expected.write_bytes(b"changed after verification")
                window.activity.open_file.click()
                assert opened.call_count == 1 and not window.activity.open_file.isEnabled()
                expected.write_bytes(b"sentinel")
            window.activity.details.setChecked(False)
            assert not window.download_button.isEnabled()
        assert expected.read_bytes() == b"sentinel"
        expected.unlink()
        assert window.audio_format.currentData() == "mp3"
        assert window.bitrate.currentData() == "auto"
        window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
        assert window.path_preview.toPlainText().endswith(".flac")
        assert window.bitrate.currentData() == "disable"
        assert not window.bitrate.isEnabled()
        window.audio_format.setCurrentIndex(window.audio_format.findData("opus"))
        assert window.bitrate.isEnabled()
        assert window.bitrate.findData("320k") == -1
        window.bitrate.setCurrentIndex(window.bitrate.findData("128k"))
        assert window.download_button.isEnabled()
        assert window._download is None
        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start") as start:
            window.tabs.setCurrentWidget(window.download_tab)
            window.download_button.click()
            assert window.tabs.currentWidget() is window.activity_scroll
            assert not window.download_actions.isVisible()
            assert not window.empty_activity.isVisible()
            assert start.call_args.kwargs == {"authorized": True, "audio_format": "opus", "bitrate": "128k"}
            assert window.audio_format.isEnabled() and window.bitrate.isEnabled()
            assert not window.download_button.isEnabled()
            window._download.finished.emit({"event": "cancelled"})
        window.audio_format.setCurrentIndex(window.audio_format.findData("mp3"))
        assert window.bitrate.currentData() == "auto"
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
            assert window.preview_button.isEnabled()
            assert window.advanced_toggle.isEnabled()
            assert window.advanced_options.isEnabled()
            assert not window.download_button.isEnabled()
            window._download.event.emit({"event": "stage", "stage": "converting"})
            assert window.status.text() == "Converting audio"
            window._download.finished.emit({"event": "cancelled"})
            assert window.status.text() == "Operation cancelled."
            assert window._download is None

        def mock_completed_job(name, audio_format="mp3"):
            job = Path(root).resolve() / ("spotdesk-probe-" + name)
            job.mkdir()
            source = job / ("result." + audio_format)
            source.write_bytes(b"fixture (worker verification mocked)")
            from spotdesk.publication import Destination, create_child_directory

            captured = Destination.capture(job)
            identity = list(captured.identity)
            directories = {name: list(create_child_directory(captured, name).identity)
                           for name in ("home", "work", "temp")}
            window._download.event.emit({"event": "started", "job": str(job), "job_identity": identity})
            return source, {"event": "completed", "job": str(job), "path": str(source),
                            "job_identity": identity, "snapshot": list(_file_snapshot(source.lstat())),
                            "workspace_dirs": directories}

        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start"):
            # A late successful event after cancellation must never publish.
            window.download_button.click()
            source, result = mock_completed_job("cancel")
            with patch.object(window._download, "cancel"):
                window.cancel_button.click()
            window._download.finished.emit(result)
            assert "cancelled" in window.status.text()
            assert source.is_file() and not expected.exists()
            assert (source.parent / "work").is_dir()

            # Publish only on successful terminal completion.
            window.download_button.click()
            source, result = mock_completed_job("success")
            assert not expected.exists()
            window._download.finished.emit(result)
            assert window.status.text().startswith("Completed:")
            assert expected.read_bytes() == b"fixture (worker verification mocked)"
            assert not source.exists()
            if os.name == "nt":
                assert not source.parent.exists()
            assert window.open_button.isEnabled()
            assert not window.download_button.isEnabled()

            # A destination that appears during download must survive.
            window.preset.setCurrentIndex(window.preset.findData("flat"))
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
            assert window._playlist_analysis_pending and window._playlist_analysis_timer.isActive()
            window._run_pending_playlist_analysis()
            assert window._mode == "playlist"
            assert not window._playlist_analysis_pending and not window._playlist_analysis_timer.isActive()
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
            assert "1 missing" in window.path_preview.toPlainText()
            assert window.table.item(0, 4).text() == "Missing"
            assert window._download is None and not window._queue.pending
            assert not window.playlist_export_button.isEnabled()
            assert window.download_button.isEnabled()
            window.tabs.setCurrentWidget(window.download_tab)
            with patch("spotdesk.window.monotonic", return_value=100):
                window.download_button.click()
            assert window.tabs.currentWidget() is window.activity_scroll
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
            window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
            assert not window.download_button.isEnabled()
            assert window._playlist_payload is None
            assert window._playlist_analysis_pending and window._playlist_analysis_timer.isActive()
            window._run_pending_playlist_analysis()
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
        assert not window._playlist_analysis_pending and not window._playlist_analysis_timer.isActive()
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
            window.enqueue_button.click()
            assert not start.called
            first = window._queue.pending[0]
            preview_track(second_url, "Queue B")
            window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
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
            window.enqueue_button.click()
            preview_track(second_url, "Queue remaining")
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
            assert not window.download_button.isEnabled()
            assert not window.enqueue_button.isEnabled()
            window._resume_queue()
            window._start_download()
            assert start.call_count == 4 and window._download is None
            window.queue_clear_button.click()
            assert not window._queue.pending
            assert target.read_bytes() == b"keep"
    check_live_enqueue(app, url)
    check_multi_selection(app, url)
    check_imported_links(app, url)
    check_playlist_eta(app)
    check_track_activity(app)
    check_background(app)
    check_local_state(app, url)
    check_default_destination(app, url)
    check_italian(app, url)
    check_setup_message(app)
    check_compact_preview(app, url)
    window.close()
    print("GUI flow checks passed (mocked network and download)")


def check_live_enqueue(app, url):
    from spotdesk.publication import Destination

    window = MainWindow()
    window.show()
    second = url.replace("0123456789ABCDEFGHIJKL", "ABCDEFGHIJKLMNOPQRSTUV")
    third = url.replace("0123456789ABCDEFGHIJKL", "ZYXWVUTSRQPONMLKJIHGFE")

    def begin_preview(link):
        window.link.setText(link)
        window.preview_button.click()
        assert window._preview_pending

    def finish_preview(link, title):
        window._preview.finished.emit({"event": "preview", "tracks": [
            {"url": link, "title": title, "artists": ["Fixture"], "duration": 120}
        ], "unavailable_returned": 0})

    def enqueue():
        assert window.enqueue_button.isEnabled()
        window.enqueue_button.click()

    with tempfile.TemporaryDirectory() as first_root, tempfile.TemporaryDirectory() as second_root, \
            patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
            patch("spotdesk.window.DownloadProcess.start") as start, \
            patch.object(window._preview, "start"):
        window.destination.setText(first_root)
        begin_preview(url)
        finish_preview(url, "Live A")
        enqueue()
        first = window._queue.pending[0]
        assert window.tabs.currentWidget() is window.download_tab
        window.queue_start_button.click()
        assert window.tabs.currentWidget() is window.activity_scroll
        window.tabs.setCurrentWidget(window.download_tab)
        active = window._download
        original_plan = window._active_plan
        original_clock = window._activity_started
        active.event.emit({"event": "stage", "stage": "converting"})
        begin_preview(second)
        window._preview.finished.emit({"event": "error", "code": "metadata_failed"})
        assert window._download is active and window._mode == "download"
        assert window.status.text() == "Converting audio"
        assert "metadata" in window.editor_status.text()
        assert window._activity_started == original_clock
        begin_preview(second)
        finish_preview(second, "Live B")
        window.destination.setText(second_root)
        window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
        enqueue()
        waiting = window._queue.pending[0]
        assert window._queue.active is first and not window._queue.paused
        assert window._active_plan == original_plan
        assert window._activity_started == original_clock
        assert start.call_count == 1 and not window.download_button.isEnabled()
        assert waiting.payload()["root"] == str(Path(second_root).resolve())
        assert waiting.payload()["layout"]["audio_format"] == "flac"

        workspace = Path(first_root).resolve() / "spotdesk-probe-live"
        workspace.mkdir()
        source = workspace / "result.mp3"
        source.write_bytes(b"fixture (worker verification mocked)")
        identity = list(Destination.capture(workspace).identity)
        active.event.emit({"event": "started", "job": str(workspace), "job_identity": identity})
        # A finishes before another metadata preview: defer automatic dispatch
        # until the preview has settled, and keep the terminal audio result.
        begin_preview(third)
        active.finished.emit({"event": "completed", "job": str(workspace), "path": str(source),
                              "job_identity": identity, "snapshot": list(_file_snapshot(source.lstat()))})
        app.processEvents()
        assert (Path(first_root) / first.payload()["relative"]).read_bytes() == b"fixture (worker verification mocked)"
        assert not source.exists()
        assert window._queue.active is None and window._queue.pending == (waiting,)
        assert window._preview_pending and start.call_count == 1
        assert window.status.text().startswith("Completed:")
        finish_preview(third, "Unconfirmed preview")
        app.processEvents()
        assert window._queue.active is waiting and start.call_count == 2
        assert window.tabs.currentWidget() is window.download_tab
        assert start.call_args.args[1] == Destination.capture(second_root)
        assert start.call_args.kwargs["audio_format"] == "flac"

        # Add C while B runs. Cancel B while another preview is outstanding.
        begin_preview(third)
        finish_preview(third, "Live C")
        enqueue()
        queued = window._queue.pending[0]
        begin_preview(url)
        with patch.object(window._download, "cancel") as cancel:
            window.cancel_button.click()
            cancel.assert_called_once()
        window._download.finished.emit({"event": "cancelled"})
        app.processEvents()
        assert window._preview_pending and window._queue.paused and start.call_count == 2
        finish_preview(url, "Live D")
        app.processEvents()
        assert window.status.text() == "Operation cancelled."
        assert window._queue.pending == (queued,) and start.call_count == 2

        # Explicit quitting must wait for both workers; no pending job can be dispatched.
        window.queue_start_button.click()
        begin_preview(second)
        with patch("spotdesk.window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes), \
                patch.object(window._download, "cancel") as cancel_audio, \
                patch.object(window._preview, "cancel") as cancel_preview:
            window._request_exit()
            cancel_audio.assert_called_once()
            cancel_preview.assert_called_once()
        window._download.finished.emit({"event": "error", "code": "termination_failed"})
        app.processEvents()
        assert window.isVisible() and window._preview_pending and window._queue_blocked
        assert not window.enqueue_button.isEnabled()
        window._preview.finished.emit({"event": "cancelled"})
        app.processEvents()
        assert not window.isVisible() and start.call_count == 3


def check_multi_selection(app, url):
    window = MainWindow()
    window.show()
    second = url.replace("0123456789ABCDEFGHIJKL", "ABCDEFGHIJKLMNOPQRSTUV")
    third = url.replace("0123456789ABCDEFGHIJKL", "ZYXWVUTSRQPONMLKJIHGFE")
    tracks = [
        {"url": link, "title": title, "artists": ["Fixture"], "album": "Record",
         "album_artist": "Fixture", "track_number": index, "duration": 120}
        for index, (link, title) in enumerate([(url, "A"), (second, "B"), (third, "a")], 1)
    ]

    def preview(kind):
        window.link.setText(url.replace("/track/", f"/{kind}/"))
        with patch.object(window._preview, "start"):
            window.preview_button.click()
            window._preview.finished.emit({"event": "preview", "tracks": tracks, "unavailable_returned": 0})

    with tempfile.TemporaryDirectory() as root, \
            patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
            patch("spotdesk.window.DownloadProcess.start") as start:
        window.destination.setText(root)
        preview("album")
        assert window._selected_rows() == [0, 1, 2]
        assert "3 selected" in window.path_preview.toPlainText()
        assert window.table.item(1, 5).text() == str(Path("Fixture", "Record", "02 - B.mp3"))
        window.preset.setCurrentIndex(window.preset.findData("flat"))
        assert "1 conflicts" in window.path_preview.toPlainText()
        assert not window.enqueue_button.isEnabled() and not window.download_button.isEnabled()
        assert not window._queue.pending and not start.called
        window.preset.setCurrentIndex(window.preset.findData("auto"))
        window.enqueue_button.click()
        jobs = window._queue.pending
        assert [job.payload()["track"]["url"] for job in jobs] == [url, second, third]
        assert not start.called and len({job.payload()["relative"] for job in jobs}) == 3
        assert not list(Path(root).iterdir())
        window.queue_clear_button.click()

        preview("artist")
        assert window._selected_rows() == [0]
        window.playlist_select_all.click()
        assert window._selected_rows() == [0, 1, 2]
        window.download_button.click()
        assert start.call_count == 1 and len(window._queue.pending) == 2
        assert window._queue.active.payload()["track"]["url"] == url
        with patch.object(window._download, "cancel"):
            window.cancel_button.click()
        window._download.finished.emit({"event": "cancelled"})
        app.processEvents()
        assert start.call_count == 1 and window._queue.paused
        assert len(window._queue.pending) == 2
        window.queue_clear_button.click()
        assert not list(Path(root).iterdir())
    window.close()


def check_imported_links(app, url):
    window = MainWindow()
    window.show()
    playlist = url.replace("/track/", "/playlist/")
    album = url.replace("/track/", "/album/")

    def import_text(text, accepted=True):
        with patch("spotdesk.window.QInputDialog.getMultiLineText", return_value=(text, accepted)):
            window.import_links_button.click()

    with tempfile.TemporaryDirectory() as root, \
            patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
            patch("spotdesk.window.DownloadProcess.start") as start, \
            patch.object(window._preview, "start") as preview:
        window.destination.setText(root)
        import_text(f"{url}?si=test\n{playlist}\n{url}\n{album}")
        assert window.imported_links.count() == 3
        assert window.link.text() == url
        assert not preview.called and not start.called and not window._queue.pending
        import_text(f"{album}\ninvalid")
        assert "line 2" in window.status.text() and window.imported_links.count() == 3
        import_text(album, accepted=False)
        assert window.link.text() == url
        window.preview_button.click()
        preview.assert_called_once_with(url)
        assert not window.import_links_button.isEnabled() and not window.imported_links.isEnabled()
        window._preview.finished.emit({"event": "preview", "tracks": [
            {"url": url, "title": "Imported A", "artists": ["Fixture"], "duration": 120}
        ], "unavailable_returned": 0})
        window.enqueue_button.click()
        first = window._queue.pending[0]
        window.queue_start_button.click()
        active = window._download
        original_plan = window._active_plan
        import_text(f"{playlist}\n{album}")
        assert window.link.text() == playlist and window._download is active
        assert window._active_plan == original_plan and window._queue.active is first
        window.preview_button.click()
        assert preview.call_args.args == (playlist,)
        window._preview.finished.emit({"event": "preview", "tracks": [
            {"url": url, "title": "Playlist entry", "list_name": "Imported playlist"}
        ], "unavailable_returned": 0})
        assert window._source_kind == "playlist" and window._playlist_payload is None
        assert window._playlist_analysis_pending and not window._playlist_analysis_timer.isActive()
        assert not window.enqueue_button.isEnabled()
        window.imported_links.activated.emit(1)
        assert window.link.text() == album and not window._tracks
        assert not window.download_button.isEnabled() and preview.call_count == 2
        window.clear_imported_links.click()
        assert not window.imported_links.count() and window.link.text() == album
        assert window._active_plan == original_plan and start.call_count == 1
        with patch.object(active, "cancel"):
            window.cancel_button.click()
        active.finished.emit({"event": "cancelled"})
        app.processEvents()
        assert start.call_count == 1 and not window._queue.pending
    window.close()


def check_playlist_eta(app):
    window = MainWindow()
    window.show()
    tracks = [{"url": "https://open.spotify.com/track/" + letter * 22, "duration": 120}
              for letter in "ABCDE"]
    entries = [dict(url=track["url"], state="missing", relative=f"SpotDesk-fixture/{index}.mp3")
               for index, track in enumerate(tracks)]
    with tempfile.TemporaryDirectory() as root, \
            patch("spotdesk.window.DownloadProcess.start_playlist"), \
            patch("spotdesk.window.monotonic", return_value=100) as clock:
        window._run_playlist(dict(operation="update", tracks=tracks, entries=entries,
                                  selected=list(range(5)), root=root, folder="SpotDesk-fixture"))

        def progress(index, completed, when):
            clock.return_value = when
            window._download.event.emit(dict(event="playlist_progress", index=index,
                                             completed=completed, skipped=0))

        for index in range(3):
            progress(index, index, 100 + 50 * index)
            progress(index, index + 1, 145 + 50 * index)
            assert ("Estimated remaining" in window.elapsed.text()) == (index == 2)
        assert window.progress.value() == 3 and window.progress.maximum() == 5
        assert window.elapsed.text().endswith("Estimated remaining: about 2 min")
        progress(3, 3, 250)
        clock.return_value = 300
        window._update_elapsed()
        assert "Estimated remaining" not in window.elapsed.text()
        progress(3, 4, 301)
        assert window.progress.value() == 4 and "Estimated remaining" in window.elapsed.text()
        with patch.object(window._download, "cancel"):
            window.cancel_button.click()
        assert "Estimated remaining" not in window.elapsed.text()
        window._download.finished.emit({"event": "cancelled"})
        assert window._mode is None and not window._elapsed_timer.isActive()
        assert window._playlist_eta is None and not list(Path(root).iterdir())
    window.close()


def check_track_activity(app):
    from spotdesk.activity import ActivityPanel

    panel = ActivityPanel()
    panel.start_playlist(dict(
        selected=[0, 1, 2, 3], tracks=[{"title": x} for x in ("First", "Second", "Repeated", "Last")],
        entries=[dict(url=url, state=state) for url, state in
                 (("A", "existing"), ("B", "missing"), ("B", "missing"), ("C", "missing"))],
    ))
    assert panel.tracks.count() == 3 and not panel.details.isChecked()
    assert panel.tracks.item(0).text().endswith("Waiting")
    panel.observe(0, (0, 0))
    assert panel.tracks.item(0).text().endswith("Verifying existing audio")
    panel.observe(0, (0, 1))
    panel.observe(1, (0, 1))
    panel.stage("Downloading")
    assert panel.tracks.item(1).text().endswith("Downloading")
    assert panel.track_stage.text() == "Downloading"
    assert panel.track_title.text() and not panel.track_card.isHidden()
    try:
        panel.observe(3, (1, 1))
    except ValueError:
        pass
    else:
        raise AssertionError("Unexpected index accepted")
    panel.finish("failed", failed_index=1)
    assert panel.tracks.item(0).text().endswith("Verified and skipped")
    assert panel.tracks.item(1).text().endswith("Failed before publication")
    assert panel.track_stage.text() == "Failed before publication"
    assert panel.tracks.item(2).text().endswith("Not attempted")
    panel.details.setChecked(True)
    assert not panel.tracks.isHidden() and panel.log.isHidden()
    panel.log_toggle.setChecked(True)
    assert not panel.log.isHidden() and panel.log.isReadOnly()
    assert "First" not in panel.log.toPlainText() and "Downloading" in panel.log.toPlainText()
    panel.copy_log.click()
    assert app.clipboard().text() == panel.log.toPlainText()
    panel.start_single({"title": "New track"})
    panel.cancelling()
    panel.stage("Downloading")
    assert panel.tracks.item(0).text().endswith("Cancelling")
    panel.finish("cancelled")
    assert panel.tracks.count() == 1 and panel.tracks.item(0).text().endswith("Outcome unconfirmed")
    panel.close()


def check_background(app):
    from PySide6.QtWidgets import QSystemTrayIcon

    window = MainWindow()
    window.show()

    def enqueue():
        job = window._queue.enqueue("download", dict(authorized=True,
            track={"title": "Fixture"}, layout={"audio_format": "mp3"}))
        window._queue.pause()
        window._refresh()
        return job

    with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True) as available, \
            patch.object(QSystemTrayIcon, "supportsMessages", return_value=True) as messages, \
            patch.object(QSystemTrayIcon, "showMessage") as notify, \
            patch("spotdesk.window.QMessageBox.question", return_value=QMessageBox.StandardButton.No) as confirm:
        job = enqueue()
        window.close()
        assert window._background and not window.isVisible()
        assert window._queue.pending == (job,) and window._queue.paused
        assert window._background_watch.isActive() and not window._background_exit.isActive()
        confirm.assert_not_called()
        window._tray.activated.emit(QSystemTrayIcon.ActivationReason.DoubleClick)
        assert window.isVisible() and not window._background and not window._tray.isVisible()
        assert window._queue.pending == (job,) and window._queue.paused

        # A disappearing tray must not strand a paused queue.
        window.close()
        available.return_value = False
        window._check_tray()
        assert window.isVisible() and not window._background_watch.isActive()
        window.close()
        assert window.isVisible() and window._queue.pending == (job,)
        confirm.assert_called_once()
        available.return_value = True
        confirm.reset_mock()

        # A rejected explicit quit preserves the paused queue.
        window.close()
        window._request_exit()
        assert window.isVisible() and window._queue.pending == (job,)
        confirm.assert_called_once()
        confirm.reset_mock()

        # A failed hidden job restores the window without auto-resume.
        window._queue.resume()
        assert window._queue.start_next() is job
        waiting = enqueue()
        window._mode = "download"
        window.close()
        assert window._background and window._queue.active is job
        window._finish_queued("failed", {"event": "error", "code": "download_failed"})
        window._idle()
        assert window.isVisible() and not window._background
        assert window._queue.pending == (waiting,) and window._queue.paused
        notify.assert_not_called()

        # Successful final job requests notification and exit; reopening cancels exit.
        window._queue.resume()
        assert window._queue.start_next() is waiting
        window._mode = "download"
        window.close()
        window._finish_queued("completed", {"event": "completed"})
        window._idle()
        assert window._background and not window.isVisible()
        assert window._background_exit.isActive() and not window._has_work()
        notify.assert_called_once()
        window._tray.messageClicked.emit()
        assert window.isVisible() and not window._background_exit.isActive()

        # Platforms without notification support show results rather than vanish.
        job = enqueue()
        window._queue.resume()
        window._queue.start_next()
        window._mode = "download"
        window.close()
        messages.return_value = False
        window._finish_queued("completed", {"event": "completed"})
        window._idle()
        assert window.isVisible() and not window._background_exit.isActive()
        messages.return_value = True

        # A successful hidden final operation exits the application, not just its tray.
        job = enqueue()
        window._queue.resume()
        window._queue.start_next()
        window._mode = "download"
        window.close()
        window._finish_queued("completed", {"event": "completed"})
        window._idle()
        with patch("spotdesk.window.QApplication.quit") as quit_app:
            window._exit_after_notice()
            quit_app.assert_called_once()
        assert not window.isVisible() and not window._background
        assert not window._tray.isVisible() and not window._background_watch.isActive()
    print("PASS: background lifecycle, tray fallback, paused jobs, failed jobs and final exit (tray simulated).")


def check_local_state(app, url):
    from PySide6.QtCore import QSettings
    from spotdesk.local_state import LocalState

    with tempfile.TemporaryDirectory() as root:
        path = str(Path(root) / "settings.ini")
        def store():
            return LocalState(QSettings(path, QSettings.Format.IniFormat))

        window = MainWindow(store())
        window.show()
        window.destination.setText(root)
        window._set_presets("playlist")
        window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
        window.preset.setCurrentIndex(window.preset.findData("playlist-artist"))
        window.numbering.setCurrentIndex(window.numbering.findData("playlist"))
        window._save_defaults()
        with patch("spotdesk.window.QInputDialog.getText", return_value=("My FLAC", True)):
            window._save_personal_preset()
        window.close()

        other = MainWindow(store())
        other.show()
        assert other.destination.text() == root
        assert other.audio_format.currentData() == "flac" and other.bitrate.currentData() == "disable"
        assert not other.download_button.isEnabled() and not other._queue.pending
        other._set_presets("track")
        assert other.preset.currentData() == "auto" and other.numbering.currentData() == "auto"
        other._set_presets("playlist")
        assert other.preset.currentData() == "playlist-artist"
        assert other.numbering.currentData() == "playlist"
        other.audio_format.setCurrentIndex(other.audio_format.findData("mp3"))
        other._set_presets("track")
        other._populate_personal_presets_menu()
        action = next(a for a in other.personal_presets_menu.actions() if a.text() == "My FLAC")
        assert not action.isEnabled()
        other._set_presets("playlist")
        other._populate_personal_presets_menu()
        action = next(a for a in other.personal_presets_menu.actions() if a.text() == "My FLAC")
        assert action.isEnabled()
        action.trigger()
        assert other.audio_format.currentData() == "flac" and not other.download_button.isEnabled()
        other.audio_format.setCurrentIndex(other.audio_format.findData("mp3"))
        with patch("spotdesk.window.QInputDialog.getItem", return_value=("My FLAC", True)):
            other._apply_personal_preset()
        assert other.audio_format.currentData() == "flac"

        other.activity.start_single({"title": "Synthetic track", "url": url})
        other._finish_activity("cancelled")
        records = store().history()
        assert len(records) == 1 and records[0]["outcome"] == "cancelled"
        assert records[0]["counts"]["Outcome unconfirmed"] == 1
        assert "url" not in records[0] and "path" not in records[0]
        other.activity.start_single({"title": "Another track"})
        other.status.setText("Completed: fixture")
        with patch.object(other._local_state, "record", side_effect=OSError("fixture")):
            other._finish_activity("completed")
        assert other.activity.tracks.item(0).text().endswith("Completed")
        assert other.status.text().startswith("Completed: fixture")
        assert "Local history could not be saved" in other.status.text()
        assert len(store().history()) == 1
        marker = Path(root) / "audio.mp3"
        marker.write_bytes(b"untouched")
        with patch("spotdesk.window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            other._clear_history()
        assert not store().history() and marker.read_bytes() == b"untouched"
        assert "My FLAC" in store().presets() and store().defaults() is not None
        other._reset_defaults()
        assert store().defaults() is None and other.audio_format.currentData() == "mp3"
        other.close()
    print("PASS: local defaults, context-safe personal presets and terminal history (isolated settings).")


def check_default_destination(app, url):
    from PySide6.QtCore import QStandardPaths

    with tempfile.TemporaryDirectory() as root:
        music = Path(root) / "Musica"
        music.mkdir()
        expected = music.resolve() / "SpotDesk"
        with patch.object(QStandardPaths, "writableLocation", return_value=str(music)):
            window = MainWindow()
            window.show()
            app.processEvents()
            assert Path(window.destination.text()) == expected
            assert window.create_destination.isVisible()
            assert not expected.exists()
            with patch.object(window._preview, "start"):
                window.link.setText(url)
                window.preview_button.click()
                window._preview.finished.emit({"event": "preview", "tracks": [
                    {"url": url, "title": "Synthetic track", "artists": ["Fixture"], "duration": 120}
                ], "unavailable_returned": 0})
            assert not expected.exists()
            assert "Create the default destination" in window.path_preview.toPlainText()
            assert not window.download_button.isEnabled()
            window.create_destination.click()
            assert expected.is_dir() and not list(expected.iterdir())
            assert not window.create_destination.isVisible()
            assert window.download_button.isEnabled()
            assert window._download is None
            assert window.path_preview.toPlainText().endswith(str(expected / "Fixture - Synthetic track.mp3"))
            window.close()

            other = MainWindow()
            other.show()
            assert Path(other.destination.text()) == expected
            assert not other.create_destination.isVisible()
            other.close()

        # A conflicting file must not be overwritten or treated as a directory.
        expected.rmdir()
        expected.write_bytes(b"untouched")
        with patch.object(QStandardPaths, "writableLocation", return_value=str(music)):
            conflict = MainWindow()
            conflict.show()
            assert not conflict.create_destination.isVisible()
            try:
                conflict._destination_root()
            except (ValueError, OSError):
                pass
            else:
                raise AssertionError("A conflicting file was accepted")
            conflict._create_default_destination()
            assert expected.read_bytes() == b"untouched"
            conflict.close()
        expected.unlink()

        # If the original Music directory was replaced, do not create the child.
        with patch.object(QStandardPaths, "writableLocation", return_value=str(music)):
            changed = MainWindow()
            changed.show()
            music.rename(music.with_name("Original"))
            music.mkdir()
            changed._create_default_destination()
            assert not expected.exists()
            changed.close()

        with patch.object(QStandardPaths, "writableLocation", return_value=""):
            fallback = MainWindow()
            assert Path(fallback.destination.text()) == Path.home()
            assert not fallback.create_destination.isVisible()
            fallback.close()
    print("PASS: native Music default, explicit exclusive creation, preview and conflict safety.")


def check_italian(app, url):
    from PySide6.QtCore import QSettings
    from spotdesk.local_state import LocalState

    with tempfile.TemporaryDirectory() as root:
        state = LocalState(QSettings(str(Path(root) / "settings.ini"), QSettings.Format.IniFormat))
        assert state.language() == "system"
        window = MainWindow(state, language="it")
        window.show()
        assert window.preview_button.text() == "Carica link"
        assert window.link.accessibleName() == "Link Spotify"
        assert window.progress.accessibleName() == "Avanzamento operazione"
        assert window.download_scroll.widgetResizable()
        assert [window.tabs.tabText(i) for i in range(3)] == ["Download", "Attività", "Impostazioni"]
        assert not hasattr(window, "authorized")
        assert window.queue_status.text().startswith("Coda:")
        assert window.audio_format.currentData() == "mp3"
        assert window.bitrate.currentData() == "auto"
        with patch.object(window._preview, "start"):
            window.link.setText(url)
            window.preview_button.click()
            window._preview.finished.emit({"event": "error", "code": "metadata_failed"})
        assert "metadati" in window.status.text() and "connessione" in window.status.text()
        window.activity.start_single({"title": "Original title"})
        window._finish_activity("completed")
        assert window.activity.tracks.item(0).text() == "Brano 1: Original title — Completato"
        assert state.history()[0]["counts"]["Completed"] == 1
        assert state.history()[0]["outcome"] == "completed"
        with patch("spotdesk.window.QInputDialog.getItem", return_value=("English", True)):
            window._choose_language()
        assert state.language() == "en"
        window.close()
        other = MainWindow(state, language=state.language())
        assert other.preview_button.text() == "Load link"
        other.close()
    print("PASS: Italian controls, metadata errors, stable history tokens and language preference.")


def check_setup_message(app):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog
    from spotdesk import setup_dialog

    with tempfile.TemporaryDirectory() as root:
        for language in ("en", "it"):
            for failure in (False, True):
                dialog = setup_dialog.SetupDialog(Path(root), language)
                heights = []
                timer = QTimer(dialog)
                timeout = QTimer(dialog)
                timeout.setSingleShot(True)

                def inspect():
                    if dialog.action.isEnabled():
                        timer.stop()
                        dialog.resize(dialog.minimumWidth(), dialog.height())
                        dialog.layout().activate()
                        heights.append((dialog.message.height(),
                                        dialog.message.heightForWidth(dialog.message.width())))
                        dialog.reject()

                timer.timeout.connect(inspect)
                timeout.timeout.connect(dialog.reject)
                timer.start(20)
                timeout.start(5000)
                with patch.object(setup_dialog, "find_installed", return_value=None,
                                  side_effect=OSError("Controlled failure") if failure else None), \
                        patch.object(setup_dialog, "install") as never:
                    result = dialog.exec()
                    never.assert_not_called()
                timer.stop()
                timeout.stop()
                assert result == QDialog.DialogCode.Rejected
                assert len(heights) == 1, (language, failure)
                actual, required = heights[0]
                assert required > 0 and actual >= required, (language, failure, actual, required)
                assert dialog.task is None
    print("PASS: wrapped setup consent and error text in English and Italian, without downloads.")


def check_compact_preview(app, url):
    for language in ("en", "it"):
        window = MainWindow(language=language)
        window.resize(720, 520)
        window.show()
        tracks = [
            {"url": url.replace("0123456789ABCDEFGHIJKL", str(index).zfill(22)),
             "title": f"Track {index} " + "Long title " * 12,
             "artists": ["Fixture"], "album": "Record", "album_artist": "Fixture",
             "track_number": index, "duration": 120}
            for index in range(1, 65)
        ]
        with tempfile.TemporaryDirectory() as root:
            window.destination.setText(root)
            window.link.setText(url.replace("/track/", "/album/"))
            with patch.object(window._preview, "start"):
                window.preview_button.click()
                window._preview.finished.emit({
                    "event": "preview", "tracks": tracks, "unavailable_returned": 0,
                })
            assert window.table.rowCount() == 64
            assert window.options_panel.isHidden()
            assert window.audio_format.currentText() == "MP3"
            assert window.table.isColumnHidden(1)
            assert window.table.isColumnHidden(4)  # all paths are ready
            assert window.audio_format.isVisible()
            assert window.download_button.text() == window._tr("Download {count} tracks", count=64)
            if hasattr(window, "main_menu"):
                assert window.menuBar().isHidden()
                assert window.main_menu_button.isVisible()
                assert window._update_action in window.main_menu.actions()
                assert any(a.text() == window._tr("Quit SpotDesk") for a in window.main_menu.actions())
            assert len(window._selected_rows()) == 64
            window.deselect_all.click()
            assert not window._selected_rows() and not window.download_button.isEnabled()
            assert window.selection_summary.text() == window._tr(
                "{selected} of {total} tracks selected", selected=0, total=64)
            window.playlist_select_all.click()
            assert len(window._selected_rows()) == 64
            from PySide6.QtCore import Qt
            from spotdesk.window import SELECTION_COLUMN
            assert window.table.item(0, SELECTION_COLUMN).checkState() == Qt.CheckState.Checked
            assert window.table.isColumnHidden(5)
            from html import escape
            assert window.table.item(0, 0).toolTip() == "<qt>" + escape(tracks[0]["title"]) + "<br>Fixture</qt>"
            assert window.table.item(0, 0).data(Qt.ItemDataRole.AccessibleTextRole).endswith(" — Fixture")
            check = window.table.item(0, SELECTION_COLUMN)
            check.setCheckState(Qt.CheckState.Unchecked)
            assert window._selected_rows() == list(range(1, 64))
            check.setCheckState(Qt.CheckState.Checked)
            assert len(window._selected_rows()) == 64
            assert window.path_preview.isReadOnly() and window.path_preview.tabChangesFocus()
            # A deliberately long display-only path must not enlarge the footer.
            message = "<literal> " + "/".join(["long-folder" * 10] * 16)
            height = window.path_preview.height()
            window._set_path_preview(message)
            app.processEvents()
            assert window.path_preview.toPlainText() == message
            assert window.path_preview.height() == height
            assert window.path_preview.verticalScrollBar().maximum() > 0
            # Primary actions and destination stay accessible with options collapsed.
            window.download_scroll.verticalScrollBar().setValue(
                window.download_scroll.verticalScrollBar().maximum())
            app.processEvents()
            tab = window.download_tab
            for control in (window.link, window.preview_button, window.destination, window.options_toggle,
                            window.audio_format, window.bitrate, window.preset):
                assert control.isVisible()
                assert not window.download_scroll.isAncestorOf(control)
                assert tab.rect().contains(control.rect().translated(
                    control.mapTo(tab, control.rect().topLeft())))
            assert window.audio_format.isVisible()
            viewport_height = window.table.viewport().height()
            window.options_toggle.click()
            app.processEvents()
            assert window.options_panel.isVisible() and not window.options_panel.isModal()
            assert window.table.viewport().height() == viewport_height
            window.show_paths.setChecked(True)
            assert not window.table.isColumnHidden(5)
            window.show_paths.setChecked(False)
            assert window.table.isColumnHidden(5)
            for control in (window.advanced_toggle, window.options_close):
                assert control.isVisible()
                assert window.options_panel.rect().contains(control.rect().translated(
                    control.mapTo(window.options_panel, control.rect().topLeft())))
            window.advanced_toggle.setChecked(True)
            app.processEvents()
            assert window.table.viewport().height() == viewport_height
            assert window.advanced_options.isVisible()
            window.options_close.click()
            app.processEvents()
            assert window.options_panel.isHidden() and not window.options_toggle.isChecked()
            window.options_toggle.click()
            window.tabs.setCurrentWidget(window.activity_scroll)
            assert window.options_panel.isHidden() and not window.options_toggle.isChecked()
            window.tabs.setCurrentWidget(window.download_tab)
            activity_layout = window.activity_scroll.widget().layout()
            assert any(activity_layout.itemAt(index).widget() is not None
                       and activity_layout.itemAt(index).widget().isAncestorOf(window.queue_start_button)
                       for index in range(activity_layout.count()))
            central = window.centralWidget()
            for button in (window.download_button, window.enqueue_button):
                assert button.isVisible()
                assert central.rect().contains(button.rect().translated(button.mapTo(central, button.rect().topLeft())))
            assert not list(Path(root).iterdir())
        window.close()
    print("PASS: large offline preview, copyable bounded path and visible actions in English and Italian.")


if __name__ == "__main__":
    check()
