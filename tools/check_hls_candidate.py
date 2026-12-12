"""Synthetic loopback HLS and default TLS rejection checks."""
from collections import Counter
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import ssl
import json
import subprocess
import sys
import tempfile
import threading

from tools.check_conversion import create_tone
from yt_dlp import YoutubeDL
from yt_dlp.downloader import get_suitable_downloader
from yt_dlp.downloader.hls import HlsFD
from yt_dlp.downloader.external import FFmpegFD


class FixtureHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path not in {"/audio.m3u8", "/first.aac", "/second.aac"}:
            self.send_error(404)
            return
        self.server.requests[self.path] += 1
        super().do_GET()

    def log_message(self, *_):
        pass


class TLSFixtureServer(ThreadingHTTPServer):
    def get_request(self):
        connection, address = super().get_request()
        self.attempts += 1
        connection.settimeout(5)
        try:
            return self.context.wrap_socket(connection, server_side=True), address
        except BaseException:
            connection.close()
            raise


def check_tls_rejection(handler, ffmpeg):
    with TLSFixtureServer(("127.0.0.1", 0), handler) as server:
        server.requests = Counter()
        server.attempts = 0
        server.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server.context.load_cert_chain(os.environ["SPOTDESK_HLS_CERT"],
                                       os.environ["SPOTDESK_HLS_KEY"])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"https://localhost:{server.server_port}/audio.m3u8"
            result = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", url,
                                     "-map", "0:a:0", "-f", "null", "-"],
                                    capture_output=True, text=True, timeout=20)
            print("Expected default TLS rejection:", result.stderr, flush=True)
            if result.returncode == 0 or server.attempts == 0 or server.requests:
                raise RuntimeError("Default TLS did not reject untrusted peer before HTTP")
            print("PASS: default system TLS rejects untrusted local certificate", flush=True)
        finally:
            server.shutdown()
            thread.join(timeout=10)


def main():
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            and sys.argv[1:] != ["--owner-local"]):
        raise RuntimeError("Disposable CI or explicit owner-local build only")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Missing candidate FFmpeg")
    with tempfile.TemporaryDirectory(prefix="spotdesk-hls-") as directory:
        root = Path(directory)
        tone = root / "tone.wav"
        create_tone(tone)
        for name in ("first.aac", "second.aac"):
            subprocess.run([ffmpeg, "-v", "error", "-i", str(tone), "-t", "2",
                            "-c:a", "aac", "-b:a", "128k", "-f", "adts", str(root / name)],
                           check=True, timeout=30)
        (root / "audio.m3u8").write_text(
            "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:3\n"
            "#EXT-X-MEDIA-SEQUENCE:0\n#EXTINF:2.0,\nfirst.aac\n"
            "#EXTINF:2.0,\nsecond.aac\n#EXT-X-ENDLIST\n", encoding="ascii")
        handler = functools.partial(FixtureHandler, directory=str(root))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            server.requests = Counter()
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/audio.m3u8"
                info = {"url": url, "id": "synthetic-hls", "ext": "aac",
                        "protocol": "m3u8_native", "is_live": False}
                params = {"proxy": "", "socket_timeout": 5, "retries": 0,
                          "fragment_retries": 0, "noprogress": True,
                          "skip_unavailable_fragments": False,
                          "ffmpeg_location": str(Path(ffmpeg).parent)}
                output = root / "joined.aac"
                with YoutubeDL(params) as ydl:
                    selected = get_suitable_downloader(dict(info), ydl.params)
                    if selected is not HlsFD:
                        raise RuntimeError(f"Unexpected HLS downloader: {selected}")
                    success, _ = selected(ydl, ydl.params).download(str(output), dict(info))
                    if not success or not output.is_file():
                        raise RuntimeError("Native HLS fixture failed")
                    fallback = get_suitable_downloader(dict(info, protocol="m3u8"), ydl.params)
                    if fallback is not FFmpegFD:
                        raise RuntimeError(f"Unexpected delegated HLS downloader: {fallback}")
                if set(server.requests) != {"/audio.m3u8", "/first.aac", "/second.aac"}:
                    raise RuntimeError(f"Unexpected loopback requests: {server.requests}")
                expected = (root / "first.aac").read_bytes() + (root / "second.aac").read_bytes()
                if not expected or output.read_bytes() != expected:
                    raise RuntimeError("Native HLS altered or omitted encoded segment data")
                subprocess.run([ffmpeg, "-v", "error", "-xerror", "-f", "aac", "-i", str(output),
                                "-map", "0:a:0", "-f", "null", "-"], check=True, timeout=30)
                print("PASS: native yt-dlp HLS segment download and local AAC decode", flush=True)
                server.requests.clear()
                delegated = root / "delegated.m4a"
                with YoutubeDL(params) as ydl:
                    fd = fallback(ydl, ydl.params)
                    success, _ = fd.download(str(delegated), dict(info, protocol="m3u8",
                                                                  ext="m4a", acodec="aac"))
                    if not success or not delegated.is_file():
                        raise RuntimeError("Delegated HLS failed")
                if set(server.requests) != {"/audio.m3u8", "/first.aac", "/second.aac"}:
                    raise RuntimeError(f"Unexpected delegated requests: {server.requests}")
                probe = shutil.which("ffprobe")
                data = json.loads(subprocess.check_output(
                    [probe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                     "stream=codec_name,channels:format=duration", "-of", "json", str(delegated)],
                    text=True, timeout=30))
                stream = data["streams"][0]
                if (stream["codec_name"] != "aac" or stream["channels"] != 2
                        or not 3.9 <= float(data["format"]["duration"]) <= 4.3):
                    raise RuntimeError(f"Unexpected delegated media: {data}")
                subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", str(delegated),
                                "-map", "0:a:0", "-f", "null", "-"], check=True, timeout=30)
                print("PASS: upstream FFmpegFD HLS HTTP download and local AAC decode", flush=True)
            finally:
                server.shutdown()
                thread.join(timeout=10)
        check_tls_rejection(handler, ffmpeg)
        print("Scope: synthetic unencrypted HLS and negative TLS test only; no provider or positive trusted HTTPS test.")


if __name__ == "__main__":
    main()
