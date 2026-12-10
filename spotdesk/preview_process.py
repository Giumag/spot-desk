"""Non-blocking Qt process bridge for metadata previews (development runtime)."""
import json
import sys

from PySide6.QtCore import QObject, QProcess, Signal


def _error(code, message):
    return {"event": "error", "code": code, "message": message}


class PreviewProcess(QObject):
    """Run a single preview and emit exactly one terminal result.

    Cancellation applies to the metadata-only worker, not to an audio process
    tree. The application must keep this object alive until finished is emitted.
    """

    finished = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process = QProcess(self)
        self._process.setStandardErrorFile(QProcess.nullDevice())
        self._process.started.connect(self._on_started)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        self._active = False
        self._cancelled = False

    @property
    def busy(self):
        return self._active

    def _command(self, url):
        if getattr(sys, "frozen", False):
            return sys.executable, ["--preview-worker", "preview", url]
        return sys.executable, ["-m", "spotdesk.worker", "preview", url]

    def start(self, url):
        if self.busy:
            raise RuntimeError("A preview is already running")
        program, arguments = self._command(url)
        self._cancelled = False
        self._active = True
        self._process.start(program, arguments)

    def cancel(self):
        if self.busy:
            self._cancelled = True
            if self._process.state() == QProcess.ProcessState.Running:
                self._process.kill()

    def _on_started(self):
        if self._cancelled:
            self._process.kill()

    def _complete(self, result):
        if not self.busy:
            return
        self._active = False
        self.finished.emit(result)

    def _on_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._complete(
                {"event": "cancelled"} if self._cancelled else
                _error("start_failed", "Could not start metadata worker.")
            )

    def _on_finished(self, exit_code, exit_status):
        output = bytes(self._process.readAllStandardOutput())
        if self._cancelled:
            self._complete({"event": "cancelled"})
            return
        if exit_status != QProcess.ExitStatus.NormalExit:
            self._complete(_error("worker_crashed", "Metadata worker stopped unexpectedly."))
            return
        try:
            events = [json.loads(line) for line in output.splitlines()]
            if not events or not all(isinstance(event, dict) for event in events):
                raise ValueError
            result = events[-1]
            kind = result.get("event")
            if kind == "preview" and exit_code == 0:
                if (
                    len(events) != 2 or events[0].get("event") != "started"
                    or not isinstance(result.get("tracks"), list) or not result["tracks"]
                ):
                    raise ValueError
            elif kind == "error" and exit_code != 0:
                if not isinstance(result.get("code"), str):
                    raise ValueError
            else:
                raise ValueError
        except (ValueError, UnicodeError):
            result = _error("invalid_response", "Metadata worker returned an invalid response.")
        self._complete(result)
