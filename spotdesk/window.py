"""Minimal development UI. One preview and one authorized MP3 job at a time."""
from pathlib import Path
import shutil
import sys
import unicodedata

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from spotdesk.download_process import DownloadProcess
from spotdesk.duplicates import unchanged_existing_mp3
from spotdesk.links import normalize_spotify_link
from spotdesk.paths import available_presets, plan_paths
from spotdesk.preview_process import PreviewProcess
from spotdesk.publication import Destination, publish_verified


PRESETS = {
    "auto": "Automatic", "flat": "Single folder", "artist": "Artist",
    "album": "Album", "artist-album": "Artist / Album", "album-artist": "Album / Artist",
    "playlist": "Playlist", "playlist-artist": "Playlist / Artist",
    "playlist-album": "Playlist / Album", "playlist-artist-album": "Playlist / Artist / Album",
}
CONFLICTS = {
    "existing_path": "A file or folder already exists.",
    "directory_collision": "A destination folder conflicts with an existing entry.",
    "redirected_path": "A destination component redirects to another location.",
    "planned_collision": "The planned path conflicts with another track.",
}


STAGES = {
    "searching": "Searching for audio",
    "audio_metadata": "Retrieving audio information",
    "downloading": "Downloading",
    "converting": "Converting audio",
    "embedding_metadata": "Writing metadata",
    "engine_error": "Audio engine reported an error",
}
ERRORS = {
    "invalid_link": "Enter a public Spotify track, album, playlist or artist link.",
    "metadata_failed": "Could not retrieve metadata. Check the link and connection.",
    "no_tracks": "No usable tracks were returned.",
    "ffmpeg_missing": "FFmpeg is missing in this development environment.",
    "download_failed": "The audio operation failed. No successful result was confirmed.",
    "protection_failed": "Could not start the protected audio process.",
    "termination_failed": "Could not confirm process termination.",
    "existing_unverified": "Existing file could not be verified. No file was changed.",
    "verification_failed": "Could not confirm the existing file or destination. No file was changed.",
}


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SpotDesk — development preview")
        self.resize(800, 570)
        self._tracks = []
        self._source_kind = None
        self._mode = None
        self._download = None
        self._active_plan = None
        self._job = None
        self._cancel_requested = False
        self._result = None
        self._closing = False
        self._preview = PreviewProcess(self)
        self._preview.finished.connect(self._preview_finished)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        self.setCentralWidget(central)
        intro = QLabel("Paste a public Spotify link (Share → Copy link).")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        row = QHBoxLayout()
        self.link = QLineEdit()
        self.link.setPlaceholderText("https://open.spotify.com/...")
        self.link.setAccessibleName("Spotify link")
        self.preview_button = QPushButton("Preview")
        row.addWidget(self.link, 1)
        row.addWidget(self.preview_button)
        layout.addLayout(row)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Title", "Artists", "Album", "Duration"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setAccessibleName("Previewed tracks")
        layout.addWidget(self.table, 1)

        layout.addWidget(QLabel("Format: MP3 · automatic bitrate (development probe)"))
        row = QHBoxLayout()
        self.destination = QLineEdit()
        music = Path.home() / "Music"
        self.destination.setText(str(music if music.is_dir() else Path.home()))
        self.destination.setAccessibleName("Destination folder")
        self.browse = QPushButton("Browse…")
        row.addWidget(QLabel("Destination"))
        row.addWidget(self.destination, 1)
        row.addWidget(self.browse)
        layout.addLayout(row)
        self.preset = QComboBox()
        self.preset.setAccessibleName("Folder preset")
        self.preset.addItem(PRESETS["auto"], "auto")
        row = QHBoxLayout()
        row.addWidget(QLabel("Folder preset"))
        row.addWidget(self.preset, 1)
        layout.addLayout(row)
        self.advanced_toggle = QCheckBox("Advanced naming options")
        layout.addWidget(self.advanced_toggle)
        self.advanced_options = QWidget()
        advanced = QVBoxLayout(self.advanced_options)
        advanced.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.filename = QComboBox()
        self.filename.setAccessibleName("File name pattern")
        for value, label in (
            ("auto", "Automatic"), ("title", "Title"), ("artist-title", "Artist – Title"),
            ("number-title", "Number – Title"), ("number-artist-title", "Number – Artist – Title"),
        ):
            self.filename.addItem(label, value)
        self.numbering = QComboBox()
        self.numbering.setAccessibleName("Track numbering")
        self.numbering.setToolTip("Applies to automatic or numbered file names.")
        self._set_numbering(None)
        row.addWidget(QLabel("File name"))
        row.addWidget(self.filename, 1)
        row.addWidget(QLabel("Numbering"))
        row.addWidget(self.numbering, 1)
        advanced.addLayout(row)
        self.all_artists = QCheckBox("Use all track artists in names")
        self.split_compilations = QCheckBox("Group by track artist instead of album artist")
        advanced.addWidget(self.all_artists)
        advanced.addWidget(self.split_compilations)
        self.advanced_options.hide()
        layout.addWidget(self.advanced_options)
        self.advanced_toggle.toggled.connect(self.advanced_options.setVisible)
        self.path_preview = QLabel("Select a track to preview its destination.")
        self.path_preview.setAccessibleName("Planned destination")
        self.path_preview.setTextFormat(Qt.TextFormat.PlainText)
        self.path_preview.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_preview.setWordWrap(True)
        layout.addWidget(self.path_preview)
        note = QLabel("Development only: one selected track per operation. Audio comes from "
                      "external sources, not Spotify. The result is organized only after successful "
                      "worker exit; existing files are never replaced.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.authorized = QCheckBox("I have permission to download the matching audio source.")
        layout.addWidget(self.authorized)
        row = QHBoxLayout()
        self.download_button = QPushButton("Download selected track")
        self.verify_button = QPushButton("Verify existing MP3")
        self.cancel_button = QPushButton("Cancel")
        self.open_button = QPushButton("Open result folder")
        row.addWidget(self.download_button)
        row.addWidget(self.verify_button)
        row.addWidget(self.cancel_button)
        row.addStretch()
        row.addWidget(self.open_button)
        layout.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status = QLabel("Ready. This is a development preview, not a release.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.link.textChanged.connect(self._link_changed)
        self.preview_button.clicked.connect(self._start_preview)
        self.link.returnPressed.connect(self._start_preview)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.authorized.toggled.connect(self._refresh)
        self.destination.textChanged.connect(self._refresh)
        self.preset.currentIndexChanged.connect(self._refresh)
        self.filename.currentIndexChanged.connect(self._refresh)
        self.numbering.currentIndexChanged.connect(self._refresh)
        self.all_artists.toggled.connect(self._refresh)
        self.split_compilations.toggled.connect(self._refresh)
        self.browse.clicked.connect(self._browse)
        self.download_button.clicked.connect(self._start_download)
        self.verify_button.clicked.connect(self._start_verification)
        self.cancel_button.clicked.connect(self._cancel)
        self.open_button.clicked.connect(self._open_result)
        self._refresh()

    def _selected(self):
        row = self.table.currentRow()
        if 0 <= row < len(self._tracks) and self.table.selectionModel().hasSelection():
            return self._tracks[row]
        return None

    def _refresh(self):
        idle = self._mode is None and not self._closing
        self.link.setEnabled(idle)
        self.preview_button.setEnabled(idle and bool(self.link.text().strip()))
        self.table.setEnabled(idle)
        self.destination.setEnabled(idle)
        self.browse.setEnabled(idle)
        self.preset.setEnabled(idle and self._selected() is not None)
        self.advanced_toggle.setEnabled(idle and self._selected() is not None)
        self.advanced_options.setEnabled(idle and self._selected() is not None)
        planned = self._update_path_preview() if idle else None
        ready = planned is not None and not planned[1].conflict
        can_verify = planned is not None and planned[1].conflict == "existing_path"
        self.verify_button.setVisible(can_verify)
        self.verify_button.setEnabled(idle and can_verify)
        self.authorized.setEnabled(idle and self._selected() is not None)
        self.download_button.setEnabled(
            idle and ready and self.authorized.isChecked()
        )
        self.cancel_button.setEnabled(not idle and not self._closing)
        self.open_button.setEnabled(idle and self._result is not None)
        self.progress.setVisible(self._mode is not None)

    def _set_presets(self, source_kind):
        self._source_kind = source_kind
        self.preset.blockSignals(True)
        self.preset.clear()
        for value in available_presets(source_kind) if source_kind else ("auto",):
            self.preset.addItem(PRESETS[value], value)
        self.preset.blockSignals(False)
        self._set_numbering(source_kind)

    def _set_numbering(self, source_kind):
        selected = self.numbering.currentData()
        self.numbering.blockSignals(True)
        self.numbering.clear()
        self.numbering.addItem("Automatic", "auto")
        self.numbering.addItem("Album track", "album")
        if source_kind == "playlist":
            self.numbering.addItem("Playlist position", "playlist")
        self.numbering.addItem("No number", "none")
        self.numbering.setCurrentIndex(max(0, self.numbering.findData(selected)))
        self.numbering.blockSignals(False)

    def _update_path_preview(self):
        track = self._selected()
        if not track or not self._source_kind:
            self.path_preview.setText("Select a track to preview its destination.")
            return
        if not self.destination.text().strip():
            self.path_preview.setText("Choose an existing destination directory.")
            return
        try:
            root = Path(self.destination.text()).expanduser().resolve(strict=True)
            plan = plan_paths(
                root, [track], self._source_kind, self.preset.currentData(),
                playlist_name=track.get("list_name"), filename=self.filename.currentData(),
                numbering=self.numbering.currentData(), all_artists=self.all_artists.isChecked(),
                split_compilations=self.split_compilations.isChecked(),
            )[0]
            text = f"Planned destination: {root / plan.relative}"
            if plan.conflict:
                text += "\nConflict: " + CONFLICTS.get(plan.conflict, "Destination unavailable.")
            self.path_preview.setText(text)
            return root, plan
        except ValueError as exc:
            self.path_preview.setText(f"Cannot plan destination: {exc}")
        except (OSError, RuntimeError):
            self.path_preview.setText("Cannot inspect destination directory.")

    def _selection_changed(self):
        self.authorized.setChecked(False)
        self._refresh()

    def _link_changed(self):
        self._tracks = []
        self._set_presets(None)
        self.table.setRowCount(0)
        self.authorized.setChecked(False)
        self._refresh()

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose destination", self.destination.text())
        if folder:
            self.destination.setText(folder)

    def _start_preview(self):
        if self._mode is not None or self._closing:
            return
        self._link_changed()
        try:
            url = normalize_spotify_link(self.link.text())
        except ValueError:
            self.status.setText(ERRORS["invalid_link"])
            return
        self._set_presets(url.split("/")[3])
        self._mode = "preview"
        self.status.setText("Retrieving metadata…")
        self._refresh()
        self._preview.start(url)

    def _preview_finished(self, result):
        if result.get("event") == "preview":
            self._tracks = result["tracks"]
            self.table.setRowCount(len(self._tracks))
            for row, track in enumerate(self._tracks):
                artists = track.get("artists") or []
                duration = track.get("duration")
                values = [
                    track.get("title") or "", ", ".join(artists),
                    track.get("album") or "",
                    f"{duration // 60}:{duration % 60:02d}" if isinstance(duration, int) else "",
                ]
                for column, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    self.table.setItem(row, column, item)
            if self._tracks:
                self.table.selectRow(0)
            missing = result.get("unavailable_returned", 0)
            self.status.setText(
                f"{len(self._tracks)} tracks returned; {missing} unusable returned entries. "
                "The source may omit unavailable tracks."
            )
        else:
            self._show_terminal(result)
        self._idle()

    def _start_download(self):
        track = self._selected()
        if self._mode is not None or self._closing or not track or not self.authorized.isChecked():
            return
        if sys.platform not in ("win32", "darwin"):
            self.status.setText("Organized publication is available only on the Windows and macOS development targets.")
            return
        planned = self._update_path_preview()
        if planned is None or planned[1].conflict:
            self.status.setText("Resolve the destination conflict before downloading.")
            self._refresh()
            return
        root, plan = planned
        relative = plan.relative
        try:
            destination = Destination.capture(root)
        except (ValueError, OSError, RuntimeError):
            self.status.setText("Could not confirm the destination directory.")
            self._refresh()
            return
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.status.setText(ERRORS["ffmpeg_missing"])
            return
        self._mode = "download"
        self._active_plan = (destination, relative)
        self._job = None
        self._cancel_requested = False
        self._result = None
        self._download = DownloadProcess(self)
        self._download.event.connect(self._download_event)
        self._download.finished.connect(self._download_finished)
        self.status.setText("Starting protected audio operation…")
        self._refresh()
        self._download.start(track["url"], str(destination.root), ffmpeg, authorized=True)

    def _start_verification(self):
        track = self._selected()
        if self._mode is not None or self._closing or not track:
            return
        if sys.platform not in ("win32", "darwin"):
            self.status.setText("Local verification is available on the Windows and macOS development targets.")
            return
        planned = self._update_path_preview()
        if planned is None or planned[1].conflict != "existing_path":
            self.status.setText("There is no existing file to verify at this destination.")
            self._refresh()
            return
        if type(track.get("duration")) is not int or track["duration"] <= 0:
            self.status.setText("Cannot verify the existing file without track duration metadata.")
            return
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.status.setText(ERRORS["ffmpeg_missing"])
            return
        root, plan = planned
        try:
            destination = Destination.capture(root)
        except (ValueError, OSError, RuntimeError):
            self.status.setText(ERRORS["verification_failed"])
            return
        self._mode = "verify"
        self._active_plan = (destination, plan.relative)
        self._cancel_requested = False
        self._result = None
        self._download = DownloadProcess(self)
        self._download.finished.connect(self._verification_finished)
        self.status.setText("Verifying existing MP3…")
        self._refresh()
        self._download.start_verification(destination, plan.relative, track, ffmpeg)

    def _verification_finished(self, result):
        if result.get("event") == "verified" and (self._cancel_requested or self._closing):
            self.status.setText("Operation cancelled.")
        elif result.get("event") == "verified":
            try:
                destination, expected = self._active_plan
                actual = Path(result["path"])
                if (actual.anchor or tuple(unicodedata.normalize("NFC", part) for part in actual.parts)
                        != tuple(expected.parts)):
                    raise ValueError("Unexpected verified path")
                destination.check()
                if not unchanged_existing_mp3(destination.root, actual, result["snapshot"]):
                    raise ValueError("Verified path changed")
                destination.check()
                path = destination.root / actual
                self._result = path.parent
                self.status.setText(f"Skipped: existing MP3 verified at {path}. No download performed.")
            except (ValueError, OSError, RuntimeError, TypeError, KeyError):
                self.status.setText(ERRORS["verification_failed"])
        else:
            self._show_terminal(result)
        self._download.deleteLater()
        self._download = None
        self._active_plan = None
        self.authorized.setChecked(False)
        self._idle()

    def _download_event(self, item):
        if item.get("event") == "started":
            self._job = item.get("job")
        elif item.get("event") == "stage":
            self.status.setText(STAGES.get(item.get("stage"), "Processing audio"))

    def _download_finished(self, result):
        if result.get("event") == "completed" and (self._cancel_requested or self._closing):
            self.status.setText("Operation cancelled. No organized result was published.")
        elif result.get("event") == "completed":
            try:
                if (self._active_plan is None or not isinstance(self._job, str)
                        or result.get("job") != self._job or not isinstance(result.get("path"), str)):
                    raise ValueError("Unexpected result")
                destination, relative = self._active_plan
                path, retained = publish_verified(destination, relative, self._job, result["path"])
                self._result = path.parent
                message = f"Completed: {path}"
                if retained:
                    message += " (temporary result retained)"
                self.status.setText(message)
            except FileExistsError:
                self.status.setText(f"Destination conflict. Check the isolated job: {self._job}")
            except (ValueError, OSError, RuntimeError):
                self.status.setText(f"Could not confirm organized result. Check destination and isolated job: {self._job}")
        else:
            self._show_terminal(result)
        self._download.deleteLater()
        self._download = None
        self._active_plan = None
        self._job = None
        self.authorized.setChecked(False)
        self._idle()

    def _show_terminal(self, result):
        if result.get("event") == "cancelled":
            self.status.setText("Operation cancelled.")
        else:
            code = result.get("code", "unknown")
            self.status.setText(ERRORS.get(code, f"Operation failed ({code})."))

    def _idle(self):
        self._mode = None
        self._refresh()
        if self._closing:
            QTimer.singleShot(0, self.close)

    def _cancel(self):
        if self._mode == "preview":
            self._preview.cancel()
        elif self._mode in ("download", "verify"):
            self._cancel_requested = True
            self._download.cancel()
        if self._mode:
            self.status.setText("Cancelling…")

    def _open_result(self):
        if self._result is not None and self._result.is_dir():
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._result))):
                self.status.setText("Could not open the result directory.")

    def closeEvent(self, event):
        if self._mode is None:
            event.accept()
            return
        event.ignore()
        if not self._closing and QMessageBox.question(
            self, "Cancel operation?", "Cancel the active operation and close SpotDesk?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self._closing = True
            self._cancel()
            self._refresh()


def run():
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    window = MainWindow()
    window.show()
    return app.exec()
