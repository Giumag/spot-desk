"""Positive HTTPS diagnostic using an immutable CPython test WAV, not a provider."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import HTTPRedirectHandler, build_opener
import wave

URL = ("https://raw.githubusercontent.com/python/cpython/"
       "64e080d38154391ff2d2caa1161c298bb7cd8f30/Lib/test/audiodata/pluck-pcm16.wav")
SIZE = 13370
# Git blob identity obtained from the immutable CPython tree.
BLOB = "cb8627def9fd84ecd4607b122ac744bae1668ecb"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise RuntimeError("Unexpected fixture redirect")


def run():
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            and sys.argv[1:] != ["--owner-local"]):
        raise RuntimeError("Disposable CI or explicit owner-local build only")
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("Missing candidate binaries")
    with build_opener(NoRedirect()).open(URL, timeout=20) as response:
        if response.status != 200 or response.geturl() != URL:
            raise RuntimeError("Unexpected reference fixture response")
        raw = response.read(SIZE + 1)
    if len(raw) != SIZE or hashlib.sha1(b"blob " + str(SIZE).encode("ascii") + b"\0" + raw,
                                       usedforsecurity=False).hexdigest() != BLOB:
        raise RuntimeError("CPython fixture mismatch")
    with tempfile.TemporaryDirectory(prefix="spotdesk-https-") as directory:
        root = Path(directory)
        local = root / "reference.wav"
        local.write_bytes(raw)
        outputs = []
        probes = []
        for source, label in ((str(local), "local"), (URL, "https")):
            output = root / (label + ".wav")
            # Leave native default certificate verification untouched.
            # No redirects to non-HTTPS protocols or provider endpoints.
            network = ["-protocol_whitelist", "https,tls,tcp",
                       "-rw_timeout", "10000000"] if label == "https" else []
            info = subprocess.check_output(
                [ffprobe, "-v", "error", *network, "-select_streams", "a:0",
                 "-show_entries", "stream=codec_name,sample_rate,channels:format=duration",
                 "-of", "json", source], text=True, timeout=25)
            probes.append(json.loads(info))
            subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror",
                            *network, "-i", source, "-map", "0:a:0",
                            "-c:a", "pcm_s16le", "-map_metadata", "-1", str(output)],
                           check=True, timeout=25)
            with wave.open(str(output), "rb") as audio:
                outputs.append((audio.getparams(), audio.readframes(audio.getnframes())))
        if probes[0] != probes[1] or outputs[0] != outputs[1] or not outputs[0][1]:
            raise RuntimeError("HTTPS and local fixture decode differ")
        print("PASS: default system TLS accepts trusted HTTPS, both native binaries "
              "read the pinned CPython fixture and produce identical audio", flush=True)
        print("Reference SHA256:", hashlib.sha256(raw).hexdigest(), "PCM SHA256:",
              hashlib.sha256(outputs[0][1]).hexdigest(), flush=True)
        print("Scope: one trusted public source-code host; not provider compatibility.")


if __name__ == "__main__":
    run()
