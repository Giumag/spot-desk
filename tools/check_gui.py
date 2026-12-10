"""Offline UI interaction checks, in a separate QApplication process."""
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from spotdesk.window import MainWindow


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
                {"url": url, "title": "Other entry", "artists": ["Fixture"], "duration": None},
            ], "unavailable_returned": 0,
        })
    assert window.table.rowCount() == 2
    assert not window.download_button.isEnabled()
    window.authorized.setChecked(True)
    assert window.download_button.isEnabled()
    window.table.selectRow(1)
    assert not window.authorized.isChecked()
    window.authorized.setChecked(True)
    with tempfile.TemporaryDirectory() as root:
        window.destination.setText(root)
        assert window.preset.findData("playlist") == -1
        assert window.path_preview.text().endswith("Fixture - Other entry.mp3")
        window.preset.setCurrentIndex(window.preset.findData("artist"))
        expected = Path(root).resolve() / "Fixture" / "Other entry.mp3"
        assert window.path_preview.text().endswith(str(expected))
        assert not expected.parent.exists()
        expected.parent.mkdir()
        expected.write_bytes(b"sentinel")
        window.preset.setCurrentIndex(window.preset.findData("flat"))
        window.preset.setCurrentIndex(window.preset.findData("artist"))
        assert "Conflict:" in window.path_preview.text()
        assert expected.read_bytes() == b"sentinel"
        with patch("spotdesk.window.shutil.which", return_value=None):
            window.download_button.click()
            assert "FFmpeg" in window.status.text()
        with patch("spotdesk.window.shutil.which", return_value="ffmpeg"), \
                patch("spotdesk.window.DownloadProcess.start") as start:
            window.download_button.click()
            start.assert_called_once_with(url, str(Path(root)), "ffmpeg", authorized=True)
            assert not window.preview_button.isEnabled()
            window._download.event.emit({"event": "stage", "stage": "converting"})
            assert window.status.text() == "Converting audio"
            window._download.finished.emit({"event": "cancelled"})
            assert window.status.text() == "Operation cancelled."
            assert not window.authorized.isChecked()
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
        assert window.preset.findData("playlist") != -1
        expected = Path(root).resolve() / "Mix" / "07 - Fixture - Synthetic track.mp3"
        assert window.path_preview.text().endswith(str(expected))
        assert not expected.parent.exists()
    window.close()
    print("GUI flow checks passed (mocked network and download)")


if __name__ == "__main__":
    check()
