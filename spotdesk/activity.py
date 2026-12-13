"""Current/last audio operation, independent of the editable preview."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPalette
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QListWidget, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)


from spotdesk.i18n import translator


def stage_color(state, dark):
    # Observed states, not numeric progress or a prediction of success.
    colors = {
        "Waiting": ("#475569", "#b2becd"),
        "Starting": ("#3154a0", "#a9c2ff"),
        "Searching for audio": ("#3154a0", "#a9c2ff"),
        "Retrieving audio information": ("#6550a0", "#c5b5ff"),
        "Downloading": ("#146b8b", "#80d9f4"),
        "Converting audio": ("#126e75", "#85dbdd"),
        "Writing metadata": ("#326e66", "#98dcd0"),
        "Verifying existing audio": ("#6550a0", "#c5b5ff"),
        "Completed": ("#196b43", "#78d8ac"),
        "Verified and skipped": ("#196b43", "#78d8ac"),
        "Cancelling": ("#895510", "#ffd08a"),
        "Audio engine reported an error": ("#a12419", "#ffb4ab"),
        "Failed before publication": ("#a12419", "#ffb4ab"),
        "Outcome unconfirmed": ("#895510", "#ffd08a"),
    }
    return colors.get(state, colors["Waiting"])[int(dark)]


class ActivityPanel(QWidget):
    """Report observed track states; never decide publication or retry."""

    def __init__(self, parent=None, *, language="en"):
        super().__init__(parent)
        self._tr = translator(language)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setAccessibleName(self._tr("Current or last audio activity"))
        self.track_card = QWidget()
        self.track_card.setObjectName("sectionCard")
        card_layout = QVBoxLayout(self.track_card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setSpacing(4)
        self.track_title = QLabel()
        self.track_title.setProperty("visualRole", "section")
        self.track_title.setTextFormat(Qt.TextFormat.PlainText)
        self.track_title.setWordWrap(True)
        self.track_stage = QLabel()
        self.track_stage.setTextFormat(Qt.TextFormat.PlainText)
        self.track_stage.setWordWrap(True)
        card_layout.addWidget(self.track_title)
        card_layout.addWidget(self.track_stage)
        self.track_card.hide()
        self.details = QPushButton(self._tr("Show activity details"))
        self.details.setCheckable(True)
        self.log_toggle = QPushButton(self._tr("Show technical log"))
        self.log_toggle.setCheckable(True)
        for button in (self.details, self.log_toggle):
            button.setProperty("compact", True)
        self.tracks = QListWidget()
        self.tracks.setAccessibleName(self._tr("Audio activity by unique track"))
        self.tracks.setMaximumHeight(120)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setAccessibleName(self._tr("Activity log, last 2000 events"))
        self.log.setMaximumBlockCount(2000)
        self.log.setMaximumHeight(100)
        self.copy_log = QPushButton(self._tr("Copy activity log (last 2000 events)"))
        self.copy_log.clicked.connect(lambda: QApplication.clipboard().setText(self.log.toPlainText()))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.summary)
        layout.addWidget(self.track_card)
        buttons = QHBoxLayout()
        buttons.addWidget(self.details)
        buttons.addWidget(self.log_toggle)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        for widget in (self.tracks, self.log):
            layout.addWidget(widget)
        layout.addWidget(self.copy_log, 0, Qt.AlignmentFlag.AlignRight)
        self.open_file = QPushButton(self._tr("Open selected audio"))
        self.open_folder = QPushButton(self._tr("Open its folder"))
        self.open_actions = QWidget(self)
        actions = QHBoxLayout(self.open_actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addWidget(self.open_file)
        actions.addWidget(self.open_folder)
        actions.addStretch(1)
        layout.insertWidget(4, self.open_actions)
        self.open_file.clicked.connect(lambda: self._open_selected(False))
        self.open_folder.clicked.connect(lambda: self._open_selected(True))
        self.tracks.currentRowChanged.connect(self._refresh_open)
        self.details.toggled.connect(self._show_details)
        self.log_toggle.toggled.connect(self._show_log)
        self._show_details(False)
        self._show_log(False)
        self._rows = []
        self._states = []
        self._results = {}
        self._position = 0
        self._current = None
        self._counts = (0, 0)
        self._running = False
        self._cancelling = False
        self._refresh_open()
        self.hide()

    def _show_details(self, checked):
        self.details.setText(self._tr("Hide activity details" if checked else "Show activity details"))
        self.tracks.setVisible(checked)
        self.open_actions.setVisible(checked and bool(getattr(self, "_results", {})))

    def _show_log(self, checked):
        self.log_toggle.setText(self._tr("Hide technical log" if checked else "Show technical log"))
        for widget in (self.log, self.copy_log):
            widget.setVisible(checked)

    def _start(self, rows, *, playlist):
        self._rows = rows
        self._states = ["Waiting"] * len(rows)
        self._results.clear()
        self._position = 0
        self._current = None
        self._counts = (0, 0)
        self._running = True
        self._cancelling = False
        self._playlist = playlist
        self.tracks.clear()
        self.log.clear()
        self.track_card.hide()
        for index, title, _ in rows:
            self.tracks.addItem(self._tr("Track {index}: {title} — {state}", index=index + 1, title=title, state=self._tr("Waiting")))
            dark = QApplication.palette().color(QPalette.ColorRole.Base).lightness() < 128
            self.tracks.item(self.tracks.count() - 1).setForeground(QColor(stage_color("Waiting", dark)))
        if rows:
            row_height = max(24, self.tracks.sizeHintForRow(0))
            self.tracks.setFixedHeight(min(120, row_height * len(rows) + 2 * self.tracks.frameWidth() + 6))
        self.summary.setText(self._tr("Audio activity: {count} unique track(s)", count=len(rows)))
        if rows:
            self._show_stage(rows[0][1], "Waiting")
        self.log.appendPlainText(self._tr("Audio operation started: {count} unique track(s).", count=len(rows)))
        self._refresh_open()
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

    def _show_stage(self, title, state):
        dark = QApplication.palette().color(QPalette.ColorRole.Base).lightness() < 128
        color = stage_color(state, dark)
        self.track_title.setText(title)
        self.track_stage.setText(self._tr(state))
        self.track_stage.setStyleSheet(
            f"color: {color}; font-weight: 600; border-left: 3px solid {color}; padding: 5px 8px;"
        )
        self.track_card.show()

    def _set(self, position, state, *, report=True):
        index, title, _ = self._rows[position]
        self._states[position] = state
        label = self._tr("Track {index}: {title} — {state}", index=index + 1, title=title, state=self._tr(state))
        item = self.tracks.item(position)
        if item.text() == label:
            return
        item.setText(label)
        dark = QApplication.palette().color(QPalette.ColorRole.Base).lightness() < 128
        item.setForeground(QColor(stage_color(state, dark)))
        if report:
            self._show_stage(title, state)
            # Fixed state descriptions only: no raw IPC, URLs, paths or titles.
            self.log.appendPlainText(self._tr("Track {index}: {state}", index=index + 1, state=self._tr(state)))

    def observe(self, index, counts, *, result=None):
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
        if result is not None:
            self._results[self._current] = result
        self._counts = counts
        self._position += 1
        self._current = None

    def stage(self, label):
        if self._running and not self._cancelling and self._current is not None:
            self._set(self._current, label)

    def cancelling(self):
        if self._running and not self._cancelling:
            self._cancelling = True
            self.log.appendPlainText(self._tr("Cancellation requested."))
            if self._current is not None:
                self._set(self._current, "Cancelling")

    def finish(self, outcome, *, failed_index=None, result=None):
        if not self._running:
            return
        explicit_failure = (self._playlist and outcome == "failed"
                            and self._current is not None
                            and self._rows[self._current][0] == failed_index)
        if self._current is not None:
            if not self._playlist and outcome in ("completed", "skipped"):
                state = "Completed" if outcome == "completed" else "Verified and skipped"
                if result is not None:
                    self._results[self._current] = result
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
            self.log.appendPlainText(self._tr("{count} track(s): {state}.", count=waiting, state=self._tr(state)))
        self._running = False
        self._current = None
        self.summary.setText(self._tr("Last audio operation: {outcome}. Show activity details for track states.", outcome=self._tr(outcome)))
        self.log.appendPlainText(self._tr("Audio operation: {outcome}.", outcome=self._tr(outcome)))
        self._refresh_open()
        # A terminal summary has no URL, path, consent or worker payload.
        if not self._rows:
            return None
        from spotdesk.local_state import STATES
        return dict(title=self._rows[0][1][:200], outcome=outcome,
                    counts={state: self._states.count(state) for state in STATES})

    def _refresh_open(self, *_):
        enabled = not self._running and self.tracks.currentRow() in self._results
        self.open_file.setEnabled(enabled)
        self.open_folder.setEnabled(enabled)
        self.open_actions.setVisible(self.details.isChecked() and bool(self._results))

    def _open_selected(self, folder):
        if self._running:
            return
        row = self.tracks.currentRow()
        result = self._results.get(row)
        if result is None:
            return
        path = result.checked_path()
        if path is None:
            self._results.pop(row, None)
            self._refresh_open()
            self.summary.setText(self._tr("The selected audio changed or is no longer available. Verify it again."))
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent if folder else path))):
            self.summary.setText(self._tr("Could not open the selected result."))
