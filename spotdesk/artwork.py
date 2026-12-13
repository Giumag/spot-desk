"""Load only visible Spotify artwork asynchronously; never block preview or audio."""
from collections import OrderedDict

from PySide6.QtCore import QByteArray, QBuffer, QEvent, QIODevice, QObject, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from spotdesk.links import cover_url

COVER_ROLE = int(Qt.ItemDataRole.UserRole) + 1
MAX_BYTES = 1024 * 1024
MAX_SIDE = 1024
THUMB = 64
MAX_ACTIVE = 3
MAX_CACHE = 128


def thumbnail(data, content_type):
    """Decode only bounded JPEG/PNG into a small thumbnail, or return None."""
    formats = {b"image/jpeg": b"jpeg", b"image/png": b"png"}
    kind = formats.get(content_type)
    if kind is None or not data or len(data) > MAX_BYTES:
        return None
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return None
    reader = QImageReader(buffer, QByteArray(kind))
    size = reader.size()
    if not (0 < size.width() <= MAX_SIDE and 0 < size.height() <= MAX_SIDE):
        return None
    reader.setScaledSize(QSize(THUMB, THUMB))
    image = reader.read()
    return None if image.isNull() else QPixmap.fromImage(image)


def artwork_request(url):
    if cover_url(url) is None:
        raise ValueError("Unapproved artwork URL")
    request = QNetworkRequest(QUrl(url))
    attr = QNetworkRequest.Attribute
    request.setAttribute(attr.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
    request.setAttribute(attr.CookieLoadControlAttribute, QNetworkRequest.LoadControl.Manual)
    request.setAttribute(attr.CookieSaveControlAttribute, QNetworkRequest.LoadControl.Manual)
    request.setAttribute(attr.AuthenticationReuseAttribute, QNetworkRequest.LoadControl.Manual)
    request.setRawHeader(b"Accept", b"image/jpeg, image/png")
    return request


class ArtworkLoader(QObject):
    def __init__(self, table):
        super().__init__(table)
        self.table = table
        self.network = QNetworkAccessManager(self)
        self.cache = OrderedDict()
        self.active = {}
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._pump)
        table.verticalScrollBar().valueChanged.connect(self.schedule)
        table.viewport().installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize):
            self.schedule()
        return False

    def schedule(self, *_):
        self.timer.start()

    def reset(self):
        self.timer.stop()
        active = self.active
        self.active = {}
        self.cache.clear()
        for reply, _, timer in active.values():
            timer.stop()
            reply.abort()
        self.table.viewport().update()

    def pixmap(self, value):
        value = cover_url(value)
        if value in self.cache:
            self.cache.move_to_end(value)
            return self.cache[value]
        return None

    def _pump(self):
        if not self.table.isVisible() or not self.table.rowCount():
            return
        first = self.table.rowAt(0)
        if first < 0:
            return
        last = self.table.rowAt(self.table.viewport().height() - 1)
        if last < 0:
            last = self.table.rowCount() - 1
        for row in range(first, last + 1):
            if len(self.active) >= MAX_ACTIVE:
                break
            item = self.table.item(row, 0)
            url = cover_url(item.data(COVER_ROLE)) if item is not None else None
            if url is not None and url not in self.active and url not in self.cache:
                self._start(url)

    def _start(self, url):
        request = artwork_request(url)
        reply = self.network.get(request)
        reply.setReadBufferSize(65536)
        timer = QTimer(reply)
        timer.setSingleShot(True)
        timer.timeout.connect(reply.abort)
        self.active[url] = (reply, bytearray(), timer)
        reply.readyRead.connect(lambda: self._read(url, reply))
        reply.finished.connect(lambda: self._finished(url, reply))
        timer.start(8000)

    def _read(self, url, reply):
        entry = self.active.get(url)
        if entry is None or entry[0] is not reply:
            return
        data = entry[1]
        chunk = bytes(reply.readAll())
        if len(data) + len(chunk) > MAX_BYTES:
            reply.abort()
            return
        data.extend(chunk)

    def _finished(self, url, reply):
        entry = self.active.get(url)
        if entry is None or entry[0] is not reply:
            reply.deleteLater()
            return
        _, data, timer = self.active.pop(url)
        timer.stop()
        pixmap = None
        if (reply.error() == QNetworkReply.NetworkError.NoError
                and reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) == 200):
            tail = bytes(reply.readAll())
            if len(data) + len(tail) <= MAX_BYTES:
                data.extend(tail)
                kind = bytes(reply.rawHeader(b"Content-Type")).split(b";", 1)[0].strip().lower()
                pixmap = thumbnail(data, kind)
        reply.deleteLater()
        self.cache[url] = pixmap
        while len(self.cache) > MAX_CACHE:
            self.cache.popitem(last=False)
        self.table.viewport().update()
        self.schedule()
