"""Development-only, one-track audio worker. Run in a fresh process."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

from spotdesk.publication import (Destination, _file_snapshot, _ordinary,
                                  create_child_directory, stage_audio)

from spotdesk.audio import audio_options, audio_suffix, repair_upstream_tags
from spotdesk.dependency_runtime import downloader_options, managed_directory, validate_runtime
from spotdesk.duplicates import inspect_existing_audio, _same_open_file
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
def isolated_workspace(job, *, captured=None):
    """Keep upstream home-based temp/cache paths separate from existing spotDL data."""
    home = create_child_directory(job, "home")
    work = create_child_directory(job, "work")
    temporary = create_child_directory(job, "temp")
    # spotDL 4.6.0 creates ~/.spotdl and its temp directory on supported
    # platforms. Capture these ourselves before importing upstream code,
    # rather than trusting directory names found after the worker ran.
    spotdl_home = create_child_directory(home, ".spotdl")
    spotdl_temp = create_child_directory(spotdl_home, "temp")
    known = [home, work, temporary, spotdl_home, spotdl_temp]
    if captured is not None:
        captured.update({item.root.relative_to(job.root).as_posix(): item.identity for item in known})
    values = {
        "HOME": str(home.root), "USERPROFILE": str(home.root),
        "APPDATA": str(home.root), "LOCALAPPDATA": str(home.root),
        "XDG_CONFIG_HOME": str(home.root), "XDG_CACHE_HOME": str(home.root),
        "TMPDIR": str(temporary.root), "TEMP": str(temporary.root),
        "TMP": str(temporary.root),
    }
    managed = managed_directory()
    old = {key: os.environ.get(key) for key in values}
    if managed is not None:
        old["DENO_DIR"] = os.environ.get("DENO_DIR")
    old_tempdir = tempfile.tempdir
    cwd = Path.cwd()
    deno_cache = cache_parent = None
    try:
        job.check()
        for item in known:
            item.check()
        if managed is not None:
            # Deno writes a database and compiled JS, even for local eval.
            # Keep its per-operation cache out of the music workspace. Do not
            # reuse arbitrary cached code or delete unknown files after exit.
            cache_parent = Destination.capture(tempfile.gettempdir())
            if (cache_parent.root == job.root.parent
                    or cache_parent.root.is_relative_to(job.root)):
                cache_parent = Destination.capture(managed.parent)
            if (cache_parent.root == job.root.parent
                    or cache_parent.root.is_relative_to(job.root)):
                raise ValueError("No separate runtime cache location")
            deno_cache = create_child_directory(cache_parent, "spotdesk-deno-" + uuid.uuid4().hex)
            values["DENO_DIR"] = str(deno_cache.root)
        os.environ.update(values)
        tempfile.tempdir = str(temporary.root)
        os.chdir(work.root)
        yield work
        job.check()
        for item in known:
            item.check()
        if deno_cache is not None:
            cache_parent.check()
            deno_cache.check()
    finally:
        tempfile.tempdir = old_tempdir
        os.chdir(cwd)
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def download_track(url, ffmpeg, emit, *, audio_format="mp3", bitrate=None):
    audio_format, bitrate = audio_options(audio_format, bitrate)
    work = Destination.capture(Path.cwd())
    # Imports deliberately occur after workspace isolation, in a fresh process.
    from spotdl.download.downloader import Downloader
    from spotdl.types.song import Song

    initialize_spotify()
    song = Song.from_url(url)
    if normalize_spotify_link(song.url) != url:
        raise ValueError("Unexpected track identity")
    # spotDL 4.6.0 assigns ISRC to EasyID3 even when Spotify omits it.
    # Mutagen rejects None; an empty value is not a fabricated identifier.
    if song.isrc is None:
        song.isrc = ""
    downloader = Downloader({
        "output": "audio.{output-ext}", "format": audio_format, "bitrate": bitrate,
        "ffmpeg": ffmpeg, "threads": 1, "simple_tui": True,
        "overwrite": "skip", "scan_for_songs": False, "lyrics_providers": [],
        **downloader_options(),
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
        if downloader.errors or path is None:
            return None
    finally:
        downloader.progress_handler.close()
        downloader.loop.close()

    work.check()
    expected = work.root / ("audio" + audio_suffix(audio_format))
    if Path(path).absolute() != expected:
        raise ValueError("Unexpected engine output")
    if audio_format in ("m4a", "wav"):
        repair_staged_audio(work, expected, audio_format, song)
    verified = inspect_existing_audio(work.root, expected.name,
                                      {"url": url, "duration": song.duration}, ffmpeg,
                                      audio_format=audio_format)
    if verified is None:
        raise ValueError("Engine output failed audio verification")
    return verified


def repair_staged_audio(work, path, audio_format, song):
    """Repair only a regular, unlinked file in the captured isolated workspace."""
    work.check()
    if path != work.root / ("audio" + audio_suffix(audio_format)):
        raise ValueError("Unexpected repair path")
    before = _ordinary(path.lstat(), directory=False)
    if before.st_nlink != 1 or before.st_size <= 0:
        raise ValueError("Unexpected audio link")
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "r+b", buffering=0) as stream:
        opened = _ordinary(os.fstat(stream.fileno()), directory=False)
        if not _same_open_file(_file_snapshot(before), _file_snapshot(opened)):
            raise ValueError("Audio changed before repair")
        work.check()
        repair_upstream_tags(stream, audio_format, song)
        repaired = _ordinary(os.fstat(stream.fileno()), directory=False)
        work.check()
        if not _same_open_file(_file_snapshot(repaired),
                               _file_snapshot(_ordinary(path.lstat(), directory=False))):
            raise ValueError("Audio changed during repair")


def create_job(destination):
    return create_child_directory(destination, "spotdesk-probe-" + uuid.uuid4().hex)


def run_probe(value, destination, ffmpeg, output, *, destination_identity=None,
              audio_format="mp3", bitrate=None):
    def emit(event, **fields):
        print(json.dumps({"event": event, **fields}), file=output, flush=True)

    try:
        audio_format, bitrate = audio_options(audio_format, bitrate)
        suffix = audio_suffix(audio_format)
        url = normalize_spotify_link(value)
        if "/track/" not in url:
            raise ValueError
        if destination_identity is None:
            confirmed = Destination.capture(destination)
        else:
            if (not isinstance(destination_identity, (tuple, list))
                    or len(destination_identity) != 2
                    or any(type(value) is not int for value in destination_identity)):
                raise ValueError("Invalid destination identity")
            confirmed = Destination(Path(destination), tuple(destination_identity))
            confirmed.check()
    except (ValueError, OSError):
        emit("error", code="invalid_input")
        return 2

    try:
        executable = validate_runtime(ffmpeg) or shutil.which(ffmpeg)
    except (OSError, ValueError, RuntimeError):
        emit("error", code="dependencies_invalid")
        return 2
    if not executable:
        emit("error", code="ffmpeg_missing")
        return 2
    executable = str(Path(executable).resolve())

    job = None
    try:
        job = create_job(confirmed)
        confirmed.check()
        job.check()
        emit("started", job=str(job.root), job_identity=job.identity, url=url)
        workspace_dirs = {}
        with isolated_workspace(job, captured=workspace_dirs) as work:
            with open(os.devnull, "w", encoding="utf-8") as sink:
                with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                    verified = download_track(url, executable, emit,
                                              audio_format=audio_format, bitrate=bitrate)
            job.check()
            work.check()
            expected = work.root / ("audio" + suffix)
            if verified is None:
                raise ValueError("No verified output from engine")
            path, verified_snapshot = verified
            if Path(path) != expected:
                raise ValueError("Unexpected verified output")
            before = _ordinary(expected.lstat(), directory=False)
            if before.st_nlink != 1 or _file_snapshot(before) != tuple(verified_snapshot):
                raise ValueError("Audio changed after verification")
            confirmed.check()
            job.check()
            work.check()
            result = stage_audio(job, work, verified_snapshot, audio_format=audio_format)
            snapshot = _file_snapshot(_ordinary(result.lstat(), directory=False))
        confirmed.check()
        job.check()
        if _file_snapshot(result.lstat()) != snapshot:
            raise ValueError("Staged result changed")
        emit("completed", path=str(result), snapshot=snapshot, workspace_dirs=workspace_dirs)
        return 0
    except Exception as exc:
        # Keep the isolated job for diagnosis; never delete existing user files.
        emit("error", code="download_failed", error_type=type(exc).__name__,
             job=str(job.root) if job else None)
        return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("destination", help="Existing directory for isolated probe jobs")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--format", default="mp3", dest="audio_format")
    parser.add_argument("--bitrate")
    parser.add_argument("--authorized", action="store_true",
                        help="Confirm authorization to download the matching audio source")
    parser.add_argument("--guarded", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--root-identity", nargs=2, type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.authorized:
        parser.error("Use only audio you are authorized to download")
    from spotdesk.process_guard import configure_worker_subprocesses, protect_worker

    if args.guarded:
        protect_worker()
    else:
        # Playlist children inherit the parent's guarded process tree.
        # This fresh interpreter still needs the worker-only console policy.
        configure_worker_subprocesses()
    if args.guarded and args.root_identity is None:
        print(json.dumps({"event": "error", "code": "invalid_input"}), flush=True)
        return 2
    return run_probe(args.url, args.destination, args.ffmpeg, sys.stdout,
                     destination_identity=args.root_identity,
                     audio_format=args.audio_format, bitrate=args.bitrate)


if __name__ == "__main__":
    raise SystemExit(main())
