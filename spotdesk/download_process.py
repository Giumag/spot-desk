"""One-shot Qt controller for the protected development download probe."""
import json
import sys

from PySide6.QtCore import QObject, QProcess, Signal

from spotdesk.audio import audio_options
from spotdesk.process_guard import ProcessGuard
from spotdesk.publication import Destination, _valid_stat_tuple


class DownloadProcess(QObject):
    """Keep alive until finished. Only use with authorized audio."""

    event = Signal(object)
    finished = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process = QProcess(self)
        self._process.setStandardErrorFile(QProcess.nullDevice())
        self._guard = ProcessGuard(self._process)
        self._process.started.connect(self._started)
        self._process.readyReadStandardOutput.connect(self._read)
        self._process.finished.connect(self._exited)
        self._process.errorOccurred.connect(self._process_error)
        self._used = False
        self._active = False
        self._cancelled = False
        self._buffer = b""
        self._terminal = None
        self._failure = None
        self._job = None
        self._job_identity = None
        self._verification = False
        self._playlist = False
        self._payload = b""

    @property
    def busy(self):
        return self._active

    def _command(self, url, destination, ffmpeg, audio_format, bitrate):
        prefix = (["--download-worker"] if getattr(sys, "frozen", False)
                  else ["-m", "spotdesk.download_probe"])
        return sys.executable, [
            *prefix, url, str(destination.root),
            "--ffmpeg", ffmpeg, "--format", audio_format, "--bitrate", bitrate,
            "--authorized", "--guarded",
            "--root-identity", *(str(value) for value in destination.identity),
        ]

    def start(self, url, destination, ffmpeg="ffmpeg", *, authorized=False,
              audio_format="mp3", bitrate=None):
        if not authorized:
            raise ValueError("Confirm permission to download the matching audio source")
        if self._used:
            raise RuntimeError("DownloadProcess is single-use")
        if not isinstance(destination, Destination):
            destination = Destination.capture(destination)
        audio_format, bitrate = audio_options(audio_format, bitrate)
        program, args = self._command(url, destination, ffmpeg, audio_format, bitrate)
        self._used = self._active = True
        self._process.start(program, args)

    def start_verification(self, destination, relative, track, ffmpeg, *, audio_format="mp3"):
        """Check existing local audio without creating a download job."""
        audio_options(audio_format)
        if self._used:
            raise RuntimeError("DownloadProcess is single-use")
        prefix = (["--verify-worker"] if getattr(sys, "frozen", False)
                  else ["-m", "spotdesk.duplicate_worker"])
        payload = json.dumps({
            "root": str(destination.root), "identity": destination.identity,
            "relative": str(relative), "audio_format": audio_format,
            "track": {"url": track.get("url"), "duration": track.get("duration")},
        })
        self._verification = True
        self._used = self._active = True
        self._process.start(sys.executable, [*prefix, payload, "--ffmpeg", str(ffmpeg)])

    def _playlist_command(self):
        prefix = (["--playlist-worker"] if getattr(sys, "frozen", False)
                  else ["-m", "spotdesk.playlist_worker"])
        return sys.executable, prefix

    def start_playlist(self, payload):
        """Pass large playlist data over the guarded stdin, not command-line args."""
        if self._used:
            raise RuntimeError("DownloadProcess is single-use")
        program, args = self._playlist_command()
        self._payload = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        self._playlist = True
        self._used = self._active = True
        self._process.start(program, args)

    def _stop(self):
        try:
            self._guard.cancel()
        except (OSError, RuntimeError):
            self._failure = "termination_failed"
            self._process.kill()

    def cancel(self):
        if self.busy:
            self._cancelled = True
            if self._process.state() == QProcess.ProcessState.Running:
                self._stop()

    def _started(self):
        if self._cancelled:
            self._stop()
            return
        try:
            if self._playlist:
                self._guard.authorize(self._payload)
                self._payload = b""
            else:
                self._guard.authorize()
        except (OSError, RuntimeError):
            self._failure = "protection_failed"
            self._stop()

    def _read(self):
        self._buffer += bytes(self._process.readAllStandardOutput())
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            try:
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ValueError
                kind = item.get("event")
                if self._terminal is not None:
                    raise ValueError
                terminal = ("playlist_done" if self._playlist else
                            "verified" if self._verification else "completed")
                if kind in ("error", terminal):
                    self._terminal = item
                elif self._playlist:
                    if kind not in {"playlist_scope", "playlist_entry", "playlist_progress"}:
                        raise ValueError
                    self.event.emit(item)
                elif self._verification:
                    raise ValueError
                elif kind == "started":
                    if (self._job is not None or not isinstance(item.get("job"), str)
                            or not _valid_stat_tuple(item.get("job_identity"), 2)):
                        raise ValueError
                    self._job = item["job"]
                    self._job_identity = item["job_identity"]
                    self.event.emit(item)
                elif kind == "stage" and self._job is not None:
                    self.event.emit(item)
                else:
                    raise ValueError
            except (ValueError, UnicodeError):
                self._failure = "invalid_response"
                if self._process.state() == QProcess.ProcessState.Running:
                    self._stop()
        if len(self._buffer) > 1024 * 1024:
            self._failure = "invalid_response"
            self._buffer = b""
            if self._process.state() == QProcess.ProcessState.Running:
                self._stop()

    def _finish(self, result):
        if not self.busy:
            return
        try:
            self._guard.close()
        except OSError:
            result = {"event": "error", "code": "termination_failed"}
        self._active = False
        if self._job is not None:
            result.setdefault("job", self._job)
            result["job_identity"] = self._job_identity
        self.finished.emit(result)

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._finish({"event": "error", "code": "start_failed"})

    def _exited(self, code, status):
        self._read()
        if self._failure:
            result = {"event": "error", "code": self._failure}
        elif self._cancelled:
            result = {"event": "cancelled"}
        elif self._buffer or status != QProcess.ExitStatus.NormalExit:
            result = {"event": "error", "code": "worker_crashed"}
        elif self._terminal and (
            (code == 0 and self._playlist and self._terminal.get("event") == "playlist_done")
            or (code == 0 and not self._playlist and not self._verification
             and self._terminal.get("event") == "completed" and self._job
             and isinstance(self._terminal.get("path"), str)
             and _valid_stat_tuple(self._terminal.get("snapshot"), 6))
            or (code == 0 and self._verification and self._terminal.get("event") == "verified"
                and isinstance(self._terminal.get("path"), str))
            or (code != 0 and self._terminal.get("event") == "error"
                and isinstance(self._terminal.get("code"), str))
        ):
            result = self._terminal
        else:
            result = {"event": "error", "code": "invalid_response"}
        self._finish(result)
