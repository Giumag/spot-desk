"""Development-only, one-track MP3 probe. Run in a fresh process."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from spotdesk.links import normalize_spotify_link
from spotdesk.worker import initialize_spotify


_STAGES = {
    "Searching for song": "searching",
    "Getting audio meta": "audio_metadata",
    "Downloading": "downloading",
    "Converting": "converting",
    "Embedding metadata": "embedding_metadata",
    "Error": "engine_error",
}


@contextlib.contextmanager
def isolated_workspace(job):
    """Keep upstream home-based temp/cache paths separate from existing spotDL data."""
    home = job / "home"
    work = job / "work"
    home.mkdir()
    work.mkdir()
    values = {
        "HOME": str(home), "USERPROFILE": str(home),
        "APPDATA": str(home), "LOCALAPPDATA": str(home),
        "XDG_CONFIG_HOME": str(home), "XDG_CACHE_HOME": str(home),
    }
    old = {key: os.environ.get(key) for key in values}
    cwd = Path.cwd()
    try:
        os.environ.update(values)
        os.chdir(work)
        yield work
    finally:
        os.chdir(cwd)
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def download_track(url, ffmpeg, emit):
    # Imports deliberately occur after workspace isolation, in a fresh process.
    from spotdl.download.downloader import Downloader
    from spotdl.types.song import Song

    initialize_spotify()
    song = Song.from_url(url)
    # spotDL 4.6.0 assigns ISRC to EasyID3 even when Spotify omits it.
    # Mutagen rejects None; an empty value is not a fabricated identifier.
    if song.isrc is None:
        song.isrc = ""
    downloader = Downloader({
        "output": "audio.{output-ext}", "format": "mp3", "bitrate": "auto",
        "ffmpeg": ffmpeg, "threads": 1, "simple_tui": True,
        "overwrite": "skip", "scan_for_songs": False, "lyrics_providers": [],
    })
    last_stage = None

    def on_progress(tracker, message):
        nonlocal last_stage
        stage = _STAGES.get(message)
        if stage and stage != last_stage:
            last_stage = stage
            emit("stage", stage=stage)

    downloader.progress_handler.update_callback = on_progress
    try:
        _, path = downloader.download_song(song)
        return path if not downloader.errors else None
    finally:
        downloader.progress_handler.close()
        downloader.loop.close()


def verify_audio(path):
    from mutagen.mp3 import MP3

    if path.stat().st_size <= 0 or MP3(path).info.length <= 0:
        raise ValueError("Invalid MP3")


def run_probe(value, destination, ffmpeg, output):
    def emit(event, **fields):
        print(json.dumps({"event": event, **fields}), file=output, flush=True)

    try:
        url = normalize_spotify_link(value)
        if "/track/" not in url:
            raise ValueError
        root = Path(destination).resolve(strict=True)
        if not root.is_dir():
            raise ValueError
    except (ValueError, OSError):
        emit("error", code="invalid_input")
        return 2

    executable = shutil.which(ffmpeg)
    if not executable:
        emit("error", code="ffmpeg_missing")
        return 2
    executable = str(Path(executable).resolve())

    job = None
    try:
        job = Path(tempfile.mkdtemp(prefix="spotdesk-probe-", dir=root))
        emit("started", job=str(job), url=url)
        with isolated_workspace(job) as work:
            with open(os.devnull, "w", encoding="utf-8") as sink:
                with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                    path = download_track(url, executable, emit)
            expected = work / "audio.mp3"
            if (
                path is None or expected.is_symlink() or not expected.is_file()
                or Path(path).resolve() != expected.resolve()
            ):
                raise ValueError("No verified output from engine")
            verify_audio(expected)
            # Both paths are inside a new job folder. Do not publish partial files.
            result = job / "result.mp3"
            if result.exists() or result.is_symlink():
                raise FileExistsError
            expected.rename(result)
        emit("completed", path=str(result))
        return 0
    except Exception as exc:
        # Keep the isolated job for diagnosis; never delete existing user files.
        emit("error", code="download_failed", error_type=type(exc).__name__,
             job=str(job) if job else None)
        return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("destination", help="Existing directory for isolated probe jobs")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--authorized", action="store_true",
                        help="Confirm authorization to download the matching audio source")
    parser.add_argument("--guarded", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.authorized:
        parser.error("Use only audio you are authorized to download")
    if args.guarded:
        from spotdesk.process_guard import protect_worker

        protect_worker()
    return run_probe(args.url, args.destination, args.ffmpeg, sys.stdout)


if __name__ == "__main__":
    raise SystemExit(main())
