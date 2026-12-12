"""First-run managed setup dialog; no audio workers or subprocesses."""
from threading import Event

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from spotdesk.dependency_install import find_installed, install
from spotdesk.dependency_manifest import HOSTS, VERSION, native_assets
from spotdesk.dependency_runtime import prepare_root
from spotdesk.i18n import translator


class SetupTask(QThread):
    progress = Signal(object, object)

    def __init__(self, base, download, parent=None):
        super().__init__(parent)
        self.base = base
        self.download = download
        self.cancelled = Event()
        self.path = None
        self.error = None

    def run(self):
        try:
            root = prepare_root(self.base)
            assets = native_assets()
            if self.download:
                self.path = install(root, VERSION, assets, HOSTS,
                                    cancelled=self.cancelled.is_set, progress=self.progress.emit)
            else:
                self.path = find_installed(root, VERSION, assets, HOSTS,
                                           cancelled=self.cancelled.is_set)
        except Exception as exc:
            self.error = type(exc).__name__


class SetupDialog(QDialog):
    def __init__(self, base, language, parent=None):
        super().__init__(parent)
        self.base = base
        self.tr_text = translator(language)
        self.path = None
        self.task = None
        self.setWindowTitle(self.tr_text("SpotDesk setup"))
        self.setMinimumWidth(420)
        self.message = QLabel(self.tr_text("Checking local dependencies…"))
        self.message.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.action = QPushButton(self.tr_text("Install dependencies"))
        self.action.setEnabled(False)
        self.action.clicked.connect(lambda: self.start(True))
        self.cancel = QPushButton(self.tr_text("Cancel"))
        self.cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.action)
        layout = QVBoxLayout(self)
        layout.addWidget(self.message)
        layout.addWidget(self.progress)
        layout.addLayout(buttons)
        self._set_message(self.message.text())
        QTimer.singleShot(0, lambda: self.start(False) if self.isVisible() else None)

    def _set_message(self, text):
        self.message.setText(text)
        # Reserve the wrapped height at the narrowest allowed dialog width.
        # The asynchronous consent/error text is longer than the initial label.
        margins = self.layout().contentsMargins()
        width = self.minimumWidth() - margins.left() - margins.right()
        self.message.setMinimumHeight(self.message.heightForWidth(width))
        self.layout().activate()

    def start(self, download):
        if self.task is not None:
            return
        self.action.setEnabled(False)
        self.cancel.setEnabled(True)
        self.progress.setRange(0, 0)
        self._set_message(self.tr_text("Checking local dependencies…"))
        self.task = SetupTask(self.base, download, self)
        self.task.progress.connect(self.show_progress)
        self.task.finished.connect(self.finished_task)
        self.task.start()

    def show_progress(self, received, total):
        if self.task is None or self.task.cancelled.is_set():
            return
        self.progress.setRange(0, 1000)
        self.progress.setValue(received * 1000 // total)
        message = self.tr_text(
            "Prepared {received} / {total} MB." if any(
                asset.archive is not None for asset in native_assets())
            else "Downloaded {received} / {total} MB.",
            received=f"{received / 1e6:.1f}", total=f"{total / 1e6:.1f}")
        if received == total:
            message += " " + self.tr_text("Verifying files…")
        self._set_message(message)

    def finished_task(self):
        task = self.task
        self.task = None
        task.deleteLater()
        if task.cancelled.is_set():
            super().reject()
            return
        if task.path is not None:
            self.path = task.path
            self.accept()
            return
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        if task.error:
            self._set_message(self.tr_text(
                "Setup could not finish ({error}). Check your connection, available disk space and user folder permissions, then retry.",
                error=task.error))
            self.action.setText(self.tr_text("Retry"))
        else:
            assets = native_assets()
            total = sum(asset.size for asset in assets if asset.archive is None)
            text = ("FFmpeg and FFprobe are included in this local build. Download Deno ({size} MB) and prepare the dependencies in your user data folder? No administrator access is required."
                    if any(asset.archive is not None for asset in assets)
                    else "SpotDesk needs FFmpeg, FFprobe and Deno. Download {size} MB to your user data folder? No administrator access is required.")
            self._set_message(self.tr_text(text, size=f"{total / 1e6:.1f}"))
        self.action.setEnabled(True)

    def reject(self):
        if self.task is not None:
            self.task.cancelled.set()
            self.cancel.setEnabled(False)
            self._set_message(self.tr_text("Cancelling setup…"))
            return
        super().reject()

    def closeEvent(self, event):
        if self.task is not None:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)
