"""Diagnostic integration: generated audio over loopback, real upstream downloader.

Only Spotify metadata and source selection are substituted. No public media
is downloaded. Run in a fresh process with FFmpeg, FFprobe and Deno on PATH.
"""
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import logging
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
from unittest.mock import patch
import wave

from spotdesk import download_probe

URL = "https://open.spotify.com/track/0123456789ABCDEFGHIJKL"
TITLE = "SpotDesk generated tone"
ARTIST = "SpotDesk test fixture"


def generate_audio(path):
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
        audio.writeframes(b"".join(
            struct.pack("<h", int(12000 * math.sin(2 * math.pi * 440 * i / 44100)))
            for i in range(88200)
        ))


class FixtureHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path not in {"/tone.wav", "/cover.jpg"}:
            self.send_error(404)
            return
        if self.path == "/tone.wav":
            self.server.audio_requested = True
        else:
            self.server.cover_requested = True
        super().do_GET()

    def log_message(self, *_):
        pass


def check_dependencies():
    for name in ("ffmpeg", "ffprobe", "deno"):
        binary = shutil.which(name)
        if not binary:
            raise RuntimeError(f"Missing CI dependency: {name}")
        flag = "--version" if name == "deno" else "-version"
        result = subprocess.run([binary, flag], check=True, capture_output=True,
                                text=True, timeout=30)
        print(result.stdout.splitlines()[0], flush=True)
    subprocess.run(["deno", "eval", "if (2 + 2 !== 4) Deno.exit(1)"],
                   check=True, timeout=30)


def check_download(root, server):
    source_url = f"http://127.0.0.1:{server.server_port}/tone.wav"
    cover_url = f"http://127.0.0.1:{server.server_port}/cover.jpg"
    destination = root / "destination"
    destination.mkdir()
    existing = destination / "result.mp3"
    existing.write_bytes(b"existing user file")
    original_download = download_probe.download_track

    def controlled_track(url, ffmpeg, emit):
        # Import upstream only inside run_probe's isolated workspace.
        from spotdl.types.song import Song
        from spotdl.utils.config import get_temp_path
        from spotdl.utils.deno import is_deno_installed

        assert is_deno_installed(), "spotDL cannot locate Deno"
        assert get_temp_path().resolve().is_relative_to(Path.cwd().parent / "home")
        song = Song(
            name=TITLE, artists=[ARTIST], artist=ARTIST, genres=[],
            disc_number=1, disc_count=1, album_name="Diagnostic",
            album_artist=ARTIST, duration=2, year=2026, date="2026-01-01",
            track_number=1, tracks_count=1, song_id=URL.rsplit("/", 1)[-1],
            explicit=False, publisher="", url=URL, isrc=None,
            cover_url=cover_url, copyright_text=None, album_id="fixture",
            download_url=source_url,
        )
        with patch.object(download_probe, "initialize_spotify"), \
                patch.object(Song, "from_url", return_value=song) as metadata:
            result = original_download(url, ffmpeg, emit)
            metadata.assert_called_once_with(URL)
            return result

    events_out = io.StringIO()
    with patch.object(download_probe, "download_track", side_effect=controlled_track):
        status = download_probe.run_probe(URL, destination, "ffmpeg", events_out)
    events = [json.loads(line) for line in events_out.getvalue().splitlines()]
    print(json.dumps(events, indent=2), flush=True)
    assert status == 0, "Real upstream download probe failed"
    assert server.audio_requested, "The fixture was not requested via HTTP"
    assert server.cover_requested, "The cover fixture was not requested via HTTP"
    assert events[0]["event"] == "started"
    assert events[-1]["event"] == "completed"
    assert sum(e["event"] in ("completed", "error") for e in events) == 1
    stages = {e.get("stage") for e in events}
    assert {"audio_metadata", "downloading", "converting", "embedding_metadata"} <= stages
    job = Path(events[0]["job"])
    result = Path(events[-1]["path"])
    assert job.parent == destination and result == job / "result.mp3"
    assert existing.read_bytes() == b"existing user file"
    assert set(destination.iterdir()) == {job, existing}
    assert not (job / "work" / "audio.mp3").exists()

    from mutagen.mp3 import MP3
    mp3 = MP3(result)
    assert 1.8 <= mp3.info.length <= 2.2
    assert str(mp3.tags["TIT2"]) == TITLE
    assert str(mp3.tags["TPE1"]) == ARTIST
    assert str(mp3.tags["TALB"]) == "Diagnostic"
    assert mp3.tags["WOAS"].url == URL
    cover = mp3.tags["APIC:Cover"]
    assert cover.mime == "image/jpeg" and cover.data == (root / "cover.jpg").read_bytes()
    from PIL import Image
    with Image.open(io.BytesIO(cover.data)) as image:
        image.load()
        assert image.format == "JPEG" and image.size == (32, 32)
    assert not any(str(value).strip() for value in getattr(mp3.tags.get("TSRC"), "text", []))
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(result),
                    "-f", "null", "-"], check=True, timeout=30)
    print("PASS: loopback HTTP, upstream MP3 conversion, ID3 tags and JPEG cover, terminal event, "
          "and existing file preservation. Spotify and source matching not tested.")


def main():
    check_dependencies()
    logging.basicConfig(level=logging.WARNING)
    # Full chained exceptions only in this synthetic, credential-free probe.
    logging.getLogger("spotdl.download.progress_handler").setLevel(logging.DEBUG)
    with tempfile.TemporaryDirectory(prefix="spotdesk-integration-") as directory:
        root = Path(directory).resolve()
        generate_audio(root / "tone.wav")
        from PIL import Image
        with Image.new("RGB", (32, 32), (40, 100, 160)) as image:
            image.save(root / "cover.jpg", format="JPEG")
        handler = functools.partial(FixtureHandler, directory=str(root))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            server.audio_requested = False
            server.cover_requested = False
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                check_download(root, server)
            finally:
                server.shutdown()
                thread.join(timeout=10)


if __name__ == "__main__":
    main()
