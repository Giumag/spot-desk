"""Current/last audio operation, independent of the editable preview."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QLabel, QListWidget, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)


class ActivityPanel(QWidget):
    """Report observed track states; never decide publication or retry."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setAccessibleName("Current or last audio activity")
        self.details = QCheckBox("Show activity details")
        self.tracks = QListWidget()
        self.tracks.setAccessibleName("Audio activity by unique track")
        self.tracks.setMaximumHeight(120)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setAccessibleName("Activity log, last 2000 events")
        self.log.setMaximumBlockCount(2000)
        self.log.setMaximumHeight(100)
        self.copy_log = QPushButton("Copy activity log (last 2000 events)")
        self.copy_log.clicked.connect(lambda: QApplication.clipboard().setText(self.log.toPlainText()))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self.summary, self.details, self.tracks, self.log, self.copy_log):
            layout.addWidget(widget)
        self.details.toggled.connect(self._show_details)
        self._show_details(False)
        self._rows = []
        self._position = 0
        self._current = None
        self._counts = (0, 0)
        self._running = False
        self._cancelling = False
        self.hide()

    def _show_details(self, checked):
        for widget in (self.tracks, self.log, self.copy_log):
            widget.setVisible(checked)

    def _start(self, rows, *, playlist):
        self._rows = rows
        self._position = 0
        self._current = None
        self._counts = (0, 0)
        self._running = True
        self._cancelling = False
        self._playlist = playlist
        self.tracks.clear()
        self.log.clear()
        for index, title, _ in rows:
            self.tracks.addItem(f"Track {index + 1}: {title} — Waiting")
        self.summary.setText(f"Audio activity: {len(rows)} unique track(s) waiting")
        self.log.appendPlainText(f"Audio operation started: {len(rows)} unique track(s).")
        self.show()

    @staticmethod
    def _title(track):
        title = track.get("title")
        return " ".join(title.split()) if isinstance(title, str) and title.strip() else "Untitled"

    def start_single(self, track, *, verification=False):
        self._start([(0, self._title(track), "existing" if verification else "missing")], playlist=False)
        self._current = 0
        self._set(0, "Verifying existing audio" if verification else "Starting")

    def start_playlist(self, payload):
        seen = set()
        rows = []
        for index in sorted(payload["selected"]):
            entry = payload["entries"][index]
            if entry["url"] in seen:
                continue
            seen.add(entry["url"])
            rows.append((index, self._title(payload["tracks"][index]), entry["state"]))
        self._start(rows, playlist=True)

    def _set(self, position, state, *, report=True):
        index, title, _ = self._rows[position]
        label = f"Track {index + 1}: {title} — {state}"
        item = self.tracks.item(position)
        if item.text() == label:
            return
        item.setText(label)
        if report:
            self.summary.setText(label)
            # Fixed state descriptions only: no raw IPC, URLs, paths or titles.
            self.log.appendPlainText(f"Track {index + 1}: {state}")

    def observe(self, index, counts):
        """Check paired start/finish events independently of timing estimates."""
        if (not self._running or not self._playlist or self._position >= len(self._rows)
                or type(index) is not int or index != self._rows[self._position][0]):
            raise ValueError("Unexpected activity index")
        state = self._rows[self._position][2]
        if state not in ("missing", "existing"):
            raise ValueError("Unexpected activity plan")
        if self._current is None:
            if counts != self._counts:
                raise ValueError("Track completion without start")
            self._current = self._position
            self._set(self._current, "Verifying existing audio" if state == "existing" else "Starting")
            return
        expected = (self._counts[0] + int(state == "missing"),
                    self._counts[1] + int(state == "existing"))
        if counts != expected:
            raise ValueError("Unexpected track completion counts")
        self._set(self._current, "Completed" if state == "missing" else "Verified and skipped")
        self._counts = counts
        self._position += 1
        self._current = None

    def stage(self, label):
        if self._running and not self._cancelling and self._current is not None:
            self._set(self._current, label)

    def cancelling(self):
        if self._running and not self._cancelling:
            self._cancelling = True
            self.log.appendPlainText("Cancellation requested.")
            if self._current is not None:
                self._set(self._current, "Cancelling")

    def finish(self, outcome, *, failed_index=None):
        if not self._running:
            return
        explicit_failure = (self._playlist and outcome == "failed"
                            and self._current is not None
                            and self._rows[self._current][0] == failed_index)
        if self._current is not None:
            if not self._playlist and outcome in ("completed", "skipped"):
                state = "Completed" if outcome == "completed" else "Verified and skipped"
            elif explicit_failure:
                state = "Failed before publication"
            else:
                state = "Outcome unconfirmed"
            self._set(self._current, state)
            self._position += 1
        waiting = len(self._rows) - self._position
        if waiting:
            state = "Not attempted" if explicit_failure else "No start confirmed"
            for position in range(self._position, len(self._rows)):
                self._set(position, state, report=False)
            self.log.appendPlainText(f"{waiting} track(s): {state}.")
        self._running = False
        self._current = None
        self.summary.setText(f"Last audio operation: {outcome}. Show activity details for track states.")
        self.log.appendPlainText(f"Audio operation: {outcome}.")
