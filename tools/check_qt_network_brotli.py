"""Native diagnostic for the exact Qt Network wheel; not security clearance."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread

import subprocess
import sys

import PySide6
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer, QUrl, qVersion
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest


PLAIN = b"SpotDesk controlled Qt Brotli probe\n"
COMPRESSED = base64.b64decode("GyMA+EVP1pUkZROKCVkwNsZTEnyCKnRcCt+BxpfVNLDcoJNfQBA=")


def main():
    root = Path(PySide6.__file__).resolve().parent
    if sys.platform == "win32":
        import pefile

        dll = root / "Qt6Network.dll"
        with pefile.PE(str(dll)) as pe:
            imports = sorted({entry.dll.decode("ascii") for name in
                              ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
                              for entry in getattr(pe, name, [])})
    elif sys.platform == "darwin":
        dll = (root / "Qt/lib/QtNetwork.framework/Versions/A/QtNetwork").resolve(strict=True)
        imports = subprocess.check_output(["/usr/bin/otool", "-L", str(dll)], text=True).splitlines()[1:]
        imports = [line.strip() for line in imports]
    else:
        raise RuntimeError("Unsupported diagnostic platform")
    binary = dll.read_bytes()
    evidence = {"qt": qVersion(), "pyside": PySide6.__version__,
                "qt_network_sha256": hashlib.sha256(binary).hexdigest(),
                "qt_network_bytes": len(binary), "imports": imports,
                "brotli_string_present": b"brotli" in binary.lower()}
    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received[self.path] = self.headers.get("Accept-Encoding", "")
            payload = COMPRESSED if self.path == "/default" else PLAIN
            self.send_response(200)
            if self.path == "/default":
                self.send_header("Content-Encoding", "br")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    app = QCoreApplication([])
    manager = QNetworkAccessManager()
    manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))

    def request(server, path, identity=False):
        req = QNetworkRequest(QUrl(f"http://127.0.0.1:{server.server_port}{path}"))
        if identity:
            req.setRawHeader(b"Accept-Encoding", b"identity")
        reply = manager.get(req)
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        reply.finished.connect(loop.quit)
        timer.timeout.connect(loop.quit)
        timer.start(5000)
        if not reply.isFinished():
            loop.exec()
        timer.stop()
        if not reply.isFinished():
            reply.abort()
            raise RuntimeError("Loopback request timed out")
        data = bytes(reply.readAll())
        result = {"accept_encoding": received.get(path, ""),
                  "http_status": reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute),
                  "network_error": reply.error().name,
                  "decoded_expected_payload": data == PLAIN,
                  "raw_compressed_payload": data == COMPRESSED}
        reply.deleteLater()
        return result

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            evidence["identity_control"] = request(server, "/identity", identity=True)
            evidence["default_brotli"] = request(server, "/default")
        finally:
            server.shutdown()
            thread.join()
    print(json.dumps(evidence, indent=2), flush=True)
    control = evidence["identity_control"]
    default = evidence["default_brotli"]
    if (control["accept_encoding"] != "identity" or control["http_status"] != 200
            or not control["decoded_expected_payload"] or default["http_status"] != 200):
        raise RuntimeError("Invalid control or missing loopback response")
    if "br" in default["accept_encoding"].lower().replace(" ", "").split(",") and not default["decoded_expected_payload"]:
        raise RuntimeError("Advertised Brotli support did not decode the valid fixture")
    print("Diagnostic completed; no conclusion about static decoder version or vulnerability clearance.")


if __name__ == "__main__":
    main()
