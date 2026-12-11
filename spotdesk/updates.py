"""Read-only stable release lookup; never downloads or executes release assets."""
import json
import re
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from spotdesk import __version__


API = "https://api.github.com/repos/Giumag/spot-desk/releases/latest"
RELEASES = "https://github.com/Giumag/spot-desk/releases/tag/"
MAX_RESPONSE = 512 * 1024
MAX_NOTES = 12000
TAG = re.compile(r"v?(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})")


@dataclass(frozen=True)
class Release:
    tag: str
    notes: str

    @property
    def url(self):
        return RELEASES + self.tag


def _version(tag):
    match = TAG.fullmatch(tag) if isinstance(tag, str) else None
    if match is None:
        raise ValueError("Invalid stable version")
    return tuple(map(int, match.groups()))


def parse_release(data, current=__version__):
    """Only numeric stable tags; ignore URLs and assets supplied by the API."""
    if len(data) > MAX_RESPONSE:
        raise ValueError("Oversized response")
    payload = json.loads(data)
    if not isinstance(payload, dict) or payload.get("draft") is not False or payload.get("prerelease") is not False:
        raise ValueError("Not a public stable release")
    tag = payload.get("tag_name")
    remote = _version(tag)
    local = _version(current.removesuffix("-dev"))
    if remote < local or (remote == local and not current.endswith("-dev")):
        return None
    notes = payload.get("body")
    if notes is None:
        notes = ""
    if not isinstance(notes, str):
        raise ValueError("Invalid release notes")
    return Release(tag, notes[:MAX_NOTES])


class ReleaseCheck(QObject):
    finished = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.manager = QNetworkAccessManager(self)
        self.reply = None
        self.data = bytearray()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.cancel)

    def start(self):
        if self.reply is not None:
            return False
        request = QNetworkRequest(QUrl(API))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        # An explicit Accept-Encoding disables Qt HTTP auto-decompression.
        # Release metadata is small; there is no need to invoke native decoders.
        request.setRawHeader(b"Accept-Encoding", b"identity")
        request.setRawHeader(b"X-GitHub-Api-Version", b"2022-11-28")
        request.setRawHeader(b"User-Agent", b"SpotDesk")
        self.data.clear()
        self.reply = self.manager.get(request)
        self.reply.setReadBufferSize(65536)
        self.reply.readyRead.connect(self._read)
        self.reply.finished.connect(self._done)
        self.timer.start(12000)
        return True

    def _read(self):
        if self.reply is None:
            return
        self.data.extend(bytes(self.reply.readAll()))
        if len(self.data) > MAX_RESPONSE:
            self.reply.abort()

    def cancel(self):
        if self.reply is not None:
            self.reply.abort()

    def _done(self):
        reply = self.reply
        if reply is None:
            return
        self.timer.stop()
        self.reply = None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        self.data.extend(bytes(reply.readAll()))
        result, release = "error", None
        try:
            encoding = bytes(reply.rawHeader(b"Content-Encoding")).strip().lower()
            if encoding not in (b"", b"identity"):
                raise ValueError("Unexpected content encoding")
            if len(self.data) > MAX_RESPONSE:
                raise ValueError("Oversized response")
            if status == 404 and reply.error() == QNetworkReply.NetworkError.ContentNotFoundError:
                result = "no_release"
            elif status == 200 and reply.error() == QNetworkReply.NetworkError.NoError:
                release = parse_release(self.data)
                result = "available" if release is not None else "current"
        except (ValueError, TypeError, RecursionError):
            pass
        self.data.clear()
        reply.deleteLater()
        self.finished.emit(result, release)
