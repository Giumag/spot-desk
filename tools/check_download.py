"""Diagnostic integration: generated audio over loopback, real upstream downloader.

Only Spotify metadata and source selection are substituted. No public media
is downloaded. Run in a fresh process with FFmpeg, FFprobe and Deno on PATH.
"""
import argparse
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import logging
import math
import os
from pathlib import Path
import shutil
import shlex
import struct
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch
import wave

from spotdesk import download_probe
from spotdesk.audio import BITRATES, audio_options, read_audio, source_url
from spotdesk.duplicates import inspect_existing_audio
from spotdesk.dependency_runtime import downloader_options, managed_directory, managed_ffmpeg
from spotdesk.publication import Destination, cleanup_empty_workspace, publish_verified

URL = "https://open.spotify.com/track/0123456789ABCDEFGHIJKL"
TITLE = "SpotDesk generated tone"
ARTIST = "SpotDesk test fixture"


def generate_audio(path):
    with wave.open(str(path), "wb") as audio:
        audio.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
        audio.writeframes(b"".join(
            struct.pack("<hh", int(12000 * math.sin(2 * math.pi * 440 * i / 44100)),
                        int(10000 * math.sin(2 * math.pi * 660 * i / 44100)))
            for i in range(88200)
        ))


class FixtureHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/tone.wav":
            self.send_error(404)
            return
        self.server.audio_requested = True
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


def check_download(root, server, audio_format, bitrate):
    suffix = "." + audio_format
    fixture_url = f"http://127.0.0.1:{server.server_port}/tone.wav"
    destination = root / "destination"
    destination.mkdir()
    existing = destination / ("result" + suffix)
    existing.write_bytes(b"existing user file")
    original_download = download_probe.download_track
    deno_cache = None

    def controlled_track(url, ffmpeg, emit, **options):
        nonlocal deno_cache
        assert (options["audio_format"], options["bitrate"]) == (audio_format, bitrate)
        if os.name == "nt" and audio_format == "mp3" and managed_directory() is not None:
            deno_cache = Path(os.environ["DENO_DIR"])
            assert not deno_cache.is_relative_to(destination)
            # Exercise the actual pinned runtime before the upstream download.
            subprocess.run([str(managed_directory() / "deno.exe"),
                            "eval", "if (2 + 2 !== 4) Deno.exit(1)"],
                           check=True, timeout=30)
            assert any(deno_cache.iterdir()), "Deno did not create its real cache"
        # Import upstream only inside run_probe's isolated workspace.
        from spotdl.types.song import Song
        from spotdl.utils.config import get_temp_path
        from spotdl.utils.deno import is_deno_installed
        from spotdl.utils.formatter import args_to_ytdlp_options

        if managed_directory() is not None:
            ytdlp_options = args_to_ytdlp_options(shlex.split(downloader_options()["yt_dlp_args"]), {})
            assert ytdlp_options.get("cachedir") is False
        assert is_deno_installed(), "spotDL cannot locate Deno"
        assert get_temp_path().resolve().is_relative_to(Path.cwd().parent / "home")
        song = Song(
            name=TITLE, artists=[ARTIST], artist=ARTIST, genres=[],
            disc_number=2, disc_count=3, album_name="Diagnostic",
            album_artist="Diagnostic compilation", duration=2, year=2026, date="2026-01-01",
            track_number=1, tracks_count=1, song_id=URL.rsplit("/", 1)[-1],
            explicit=False, publisher="", url=URL,
            isrc=None if audio_format == "mp3" else "USAAA2600001",
            cover_url=None, copyright_text=None, album_id="fixture",
            download_url=fixture_url,
        )
        with patch.object(download_probe, "initialize_spotify"), \
                patch.object(Song, "from_url", return_value=song) as metadata:
            result = original_download(url, ffmpeg, emit, **options)
            metadata.assert_called_once_with(URL)
            return result

    events_out = io.StringIO()
    with patch.object(download_probe, "download_track", side_effect=controlled_track):
        status = download_probe.run_probe(URL, destination, managed_ffmpeg() or "ffmpeg", events_out,
                                          audio_format=audio_format, bitrate=bitrate)
    events = [json.loads(line) for line in events_out.getvalue().splitlines()]
    print(json.dumps(events, indent=2), flush=True)
    assert status == 0, "Real upstream download probe failed"
    assert server.audio_requested, "The fixture was not requested via HTTP"
    assert events[0]["event"] == "started"
    assert events[-1]["event"] == "completed"
    assert sum(e["event"] in ("completed", "error") for e in events) == 1
    stages = {e.get("stage") for e in events}
    assert {"audio_metadata", "downloading", "embedding_metadata"} <= stages
    # Same-extension disable can move a WAV without conversion.
    if audio_format != "wav":
        assert "converting" in stages
    job = Path(events[0]["job"])
    result = Path(events[-1]["path"])
    assert job.parent == destination and result == job / ("result" + suffix)
    assert existing.read_bytes() == b"existing user file"
    assert set(destination.iterdir()) == {job, existing}
    assert not (job / "work" / ("audio" + suffix)).exists()
    with result.open("rb") as stream:
        audio = read_audio(stream, audio_format)
        assert 1.8 <= audio.info.length <= 2.2
        assert source_url(audio, audio_format) == URL
        tags = audio.tags
        if audio_format in ("mp3", "wav"):
            assert str(tags["TIT2"]) == TITLE
            assert str(tags["TPE1"]) == ARTIST
            assert str(tags["TALB"]) == "Diagnostic"
            assert str(tags["TPE2"]) == "Diagnostic compilation"
            assert str(tags["TPOS"]) == "2/3"
            if audio_format == "mp3":
                assert not any(str(value).strip() for value in getattr(tags.get("TSRC"), "text", []))
            else:
                assert str(tags["TSRC"]) == "USAAA2600001"
        elif audio_format == "m4a":
            assert tags["\xa9nam"] == [TITLE]
            assert tags["\xa9ART"] == [ARTIST]
            assert tags["\xa9alb"] == ["Diagnostic"]
            assert tags["aART"] == ["Diagnostic compilation"]
            assert tags["disk"] == [(2, 3)]
            assert tags["----:spotdl:ISRC"] == [b"USAAA2600001"]
        else:
            assert tags["title"] == [TITLE]
            assert tags["artist"] == [ARTIST]
            assert tags["album"] == ["Diagnostic"]
            assert tags["albumartist"] == ["Diagnostic compilation"]
            assert tags["discnumber"] == ["2"]
            assert tags["disctotal"] == ["3"]
            assert tags["isrc"] == ["USAAA2600001"]
    track = {"url": URL, "duration": 2}
    ffmpeg = shutil.which("ffmpeg")
    verified = inspect_existing_audio(destination, result.relative_to(destination), track,
                                      ffmpeg, audio_format=audio_format)
    assert verified is not None and list(verified[1]) == events[-1]["snapshot"]
    final, retained = publish_verified(Destination.capture(destination), "organized" + suffix,
                                       Destination(job, tuple(events[0]["job_identity"])), result,
                                       snapshot=verified[1], audio_format=audio_format)
    assert not retained and not result.exists()
    assert existing.read_bytes() == b"existing user file"
    assert inspect_existing_audio(destination, final.name, track, ffmpeg,
                                  audio_format=audio_format) is not None
    # Report only the names/types of entries generated by this synthetic,
    # credential-free loopback fixture; never inspect actual user workspaces.
    print("Fixture workspace inventory:", sorted(
        (entry.relative_to(job).as_posix(), "directory" if entry.is_dir() else "file")
        for entry in job.rglob("*")), flush=True)
    cleaned = cleanup_empty_workspace(Destination.capture(destination),
                                      Destination(job, tuple(events[0]["job_identity"])),
                                      events[-1]["workspace_dirs"])
    print("Fixture workspace removed:", cleaned, flush=True)
    if cleaned:
        assert not job.exists()
    if deno_cache is not None:
        assert cleaned and not job.exists(), "Managed MP3 left a workspace in the library"
        assert any(deno_cache.iterdir()), "Runtime cache must not be blindly removed"
        print("PASS: real Deno cache outside library, verified MP3 workspace removed", flush=True)
    assert existing.read_bytes() == b"existing user file"
    assert final.is_file()
    print(f"PASS: loopback HTTP, upstream {audio_format}/{bitrate}, real tags, "
          "verified audio and organized publication. Spotify and source matching not tested.")


def main():
    from spotdesk.process_guard import configure_worker_subprocesses

    configure_worker_subprocesses()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=BITRATES)
    parser.add_argument("--bitrate")
    args = parser.parse_args()
    if args.format is None:
        if args.bitrate is not None:
            parser.error("--bitrate requires --format")
        check_dependencies()
        # Every upstream import must start inside a fresh isolated workspace.
        for fmt, rates in BITRATES.items():
            rate = "auto" if fmt == "mp3" else ("128k" if rates else "disable")
            subprocess.run([sys.executable, "-m", "tools.check_download",
                            "--format", fmt, "--bitrate", rate], check=True, timeout=150)
        return
    audio_format, bitrate = audio_options(args.format, args.bitrate)
    logging.basicConfig(level=logging.WARNING)
    # Full chained exceptions only in this synthetic, credential-free probe.
    logging.getLogger("spotdl.download.progress_handler").setLevel(logging.DEBUG)
    with tempfile.TemporaryDirectory(prefix="spotdesk-integration-") as directory:
        root = Path(directory).resolve()
        generate_audio(root / "tone.wav")
        handler = functools.partial(FixtureHandler, directory=str(root))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            server.audio_requested = False
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                check_download(root, server, audio_format, bitrate)
            finally:
                server.shutdown()
                thread.join(timeout=10)


if __name__ == "__main__":
    main()
