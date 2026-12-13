"""Guarded playlist planning, sequential update and export.

Every download is a fresh upstream worker in the inherited native process
tree. No shell, no global library scan, no replacement of user files.
"""
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys

from spotdesk.audio import audio_options, audio_suffix
from spotdesk.dependency_runtime import validate_runtime
from spotdesk.duplicates import inspect_existing_audio, unchanged_existing_audio
from spotdesk.playlist_scope import (PlaylistBusy, export_m3u8, load_playlist_scope,
                                     playlist_mutation_lock)
from spotdesk.publication import (Destination, _valid_stat_tuple, cleanup_empty_workspace,
                                  publish_verified)
from spotdesk.result_file import confirmed_result


def entry_data(entry):
    return dict(url=entry.url, relative=entry.relative.as_posix(),
                state=entry.state, conflict=entry.conflict)


def _result_evidence(destination, expected, actual, snapshot, *, published=False):
    result = confirmed_result(destination, expected, actual.relative_to(destination.root),
                              snapshot, published=published)
    if result is not None:
        return dict(relative=result.relative.as_posix(), snapshot=list(result.snapshot))
    return None


def _download_command(track, destination, ffmpeg, *, audio_format="mp3", bitrate=None):
    audio_format, bitrate = audio_options(audio_format, bitrate)
    prefix = (["--download-worker"] if getattr(sys, "frozen", False)
              else ["-m", "spotdesk.download_probe"])
    return [sys.executable, *prefix, track["url"], str(destination.root),
            "--ffmpeg", ffmpeg, "--format", audio_format, "--bitrate", bitrate,
            "--authorized", "--root-identity",
            *(str(value) for value in destination.identity)]


class TrackDownloadFailed(ValueError):
    """Explicit child failure before any organized publication."""


def download_one(track, destination, ffmpeg, emit, *, audio_format="mp3", bitrate=None):
    """Run a fresh child only after the parent has entered its guarded tree."""
    command = _download_command(track, destination, ffmpeg, audio_format=audio_format, bitrate=bitrate)
    job = terminal = None
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as child:
        try:
            for line in child.stdout:
                event = json.loads(line)
                if terminal is not None:
                    raise ValueError("Unexpected event after terminal")
                kind = event.get("event")
                if (kind == "started" and job is None and isinstance(event.get("job"), str)
                        and _valid_stat_tuple(event.get("job_identity"), 2)):
                    job = Destination(Path(event["job"]), tuple(event["job_identity"]))
                    if (job.root.parent != destination.root or not job.root.name.startswith("spotdesk-probe-")
                            or event.get("url") != track["url"]):
                        raise ValueError("Unexpected job path or track")
                    job.check()
                    emit("playlist_progress", workspace=str(job.root))
                elif kind == "stage" and job is not None:
                    emit("playlist_progress", stage=event.get("stage"))
                elif kind in {"error", "completed"}:
                    terminal = event
                else:
                    raise ValueError("Unexpected download event")
        except Exception:
            child.kill()
            raise
        code = child.wait()
    if (code == 1 and terminal is not None and terminal.get("event") == "error"
            and terminal.get("code") == "download_failed" and job is not None
            and terminal.get("job") == str(job.root)):
        destination.check()
        job.check()
        raise TrackDownloadFailed("Child reported download failure in its isolated workspace")
    if (code != 0 or terminal is None or terminal.get("event") != "completed"
            or job is None or not isinstance(terminal.get("path"), str)
            or not _valid_stat_tuple(terminal.get("snapshot"), 6)):
        raise ValueError("Download worker did not confirm success")
    job.check()
    return job, terminal["path"], tuple(terminal["snapshot"]), terminal.get("workspace_dirs")


def run_playlist(payload, output):
    def emit(event, **fields):
        print(json.dumps({"event": event, **fields}), file=output, flush=True)

    completed = skipped = 0
    operation = None
    locks = ExitStack()
    try:
        operation = payload["operation"]
        destination = Destination(Path(payload["root"]), tuple(payload["identity"]))
        if (not destination.root.is_absolute() or len(destination.identity) != 2
                or any(type(value) is not int for value in destination.identity)):
            raise ValueError("Invalid root")
        scope = load_playlist_scope(destination, payload["playlist_url"],
                                    payload["state_dir"], **payload["layout"])
        audio_format, bitrate = audio_options(scope.audio_format, payload.get("bitrate"))
        suffix = audio_suffix(audio_format)
        tracks = payload["tracks"]
        try:
            ffmpeg = validate_runtime(payload["ffmpeg"]) or payload["ffmpeg"]
        except (OSError, ValueError, RuntimeError):
            emit("error", code="dependencies_invalid", completed=0, skipped=0)
            return 1
        if not isinstance(tracks, list) or not tracks:
            raise ValueError("No tracks")
        if operation == "plan":
            entries = scope.plan(tracks, ffmpeg, playlist_name=payload["playlist_name"])
            emit("playlist_scope", folder=scope.folder,
                 identity=list(scope.child.identity) if scope.child else None)
            for index, entry in enumerate(entries):
                emit("playlist_entry", index=index, **entry_data(entry))
            emit("playlist_done", operation=operation, count=len(entries))
            return 0
        if operation not in {"update", "export"} or not isinstance(ffmpeg, str) or not ffmpeg:
            raise ValueError("Unknown playlist operation")
        expected_identity = list(scope.child.identity) if scope.child else None
        if (payload["folder"] != scope.folder or payload["scope_identity"] != expected_identity):
            raise ValueError("Playlist scope changed; preview again")
        if operation == "export":
            if payload.get("unavailable_returned") != 0:
                raise ValueError("Playlist metadata incomplete")
            locks.enter_context(playlist_mutation_lock(scope.state_path.parent))
            scope.check()
            path, retained = export_m3u8(scope, tracks, ffmpeg, payload["filename"])
            emit("playlist_done", operation=operation, path=str(path), retained=retained)
            return 0
        if payload.get("authorized") is not True:
            raise ValueError("Download permission not confirmed")
        selected = payload["selected"]
        if (not isinstance(selected, list) or not selected
                or any(type(index) is not int or not 0 <= index < len(tracks) for index in selected)
                or len(set(selected)) != len(selected)):
            raise ValueError("Invalid selection")
        expected = payload["entries"]
        entries = scope.plan(tracks, ffmpeg, playlist_name=payload["playlist_name"])
        if [entry_data(entry) for entry in entries] != expected:
            emit("error", code="playlist_changed")
            return 1
        if any(entries[index].state == "conflict" for index in selected):
            emit("error", code="playlist_conflict")
            return 1
        # No writes or lock files before checking consent and the confirmed plan.
        # Another instance may have changed the association during planning.
        locks.enter_context(playlist_mutation_lock(scope.state_path.parent))
        scope.check()
        scope = scope.activate()
        seen = set()
        for index in sorted(selected):
            entry = entries[index]
            track = tracks[index]
            if entry.url in seen:
                continue
            seen.add(entry.url)
            scope.check()
            emit("playlist_progress", index=index, completed=completed, skipped=skipped)
            if entry.state == "existing":
                verified = inspect_existing_audio(destination.root, entry.relative, track, ffmpeg,
                                                  audio_format=audio_format)
                scope.check()
                if verified is None or not unchanged_existing_audio(
                        destination.root, verified[0].relative_to(destination.root), verified[1],
                        audio_format=audio_format):
                    raise ValueError("Existing audio changed")
                skipped += 1
                emit("playlist_progress", index=index, completed=completed, skipped=skipped,
                     result=_result_evidence(destination, entry.relative, verified[0], verified[1]))
                continue
            if entry.state != "missing":
                raise ValueError("Unresolved track")
            # A fresh full-plan check above covers planned collisions. Check the
            # individual path once more before starting network work, then rely
            # on native no-clobber publication for a late conflicting entry.
            from spotdesk.playlist_update import _previous_absent

            if not _previous_absent(destination.root, entry.relative, audio_format=audio_format):
                raise FileExistsError("Destination appeared")
            try:
                job, reported, snapshot, workspace_dirs = download_one(
                    track, scope.child, ffmpeg, emit, audio_format=audio_format, bitrate=bitrate)
            except TrackDownloadFailed:
                # A child error cannot justify a retry if the scope or target
                # changed, or if publication/association is uncertain.
                scope.check()
                if not _previous_absent(destination.root, entry.relative, audio_format=audio_format):
                    raise FileExistsError("Destination appeared during failed download")
                remaining = {entries[i].url for i in selected} - seen
                emit("error", code="playlist_download_failed", completed=completed, skipped=skipped,
                     failed_index=index, failed_url=entry.url, not_attempted=len(remaining),
                     scope_identity=list(scope.child.identity))
                return 1
            scope.check()
            job.check()
            source = Path(reported)
            if (job.root.parent != scope.child.root or not job.root.name.startswith("spotdesk-probe-")
                    or source != job.root / ("result" + suffix)):
                raise ValueError("Unexpected job path")
            verified = inspect_existing_audio(scope.child.root, source.relative_to(scope.child.root),
                                              track, ffmpeg, audio_format=audio_format)
            scope.check()
            if (verified is None or verified[1] != snapshot or not unchanged_existing_audio(
                    scope.child.root, verified[0].relative_to(scope.child.root), verified[1],
                    audio_format=audio_format)):
                raise ValueError("New audio could not be verified")
            relative = entry.relative.relative_to(scope.folder)
            path, retained = publish_verified(scope.child, relative, job, source, snapshot=snapshot,
                                              audio_format=audio_format)
            try:
                scope = scope.record_published(path.relative_to(destination.root), track, ffmpeg)
            except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError,
                    subprocess.SubprocessError):
                # Publication has committed. The association may or may not have
                # committed; never remove or adopt the audio to repair it.
                emit("error", code="playlist_record_failed", completed=completed, skipped=skipped)
                return 1
            completed += 1
            evidence = _result_evidence(destination, entry.relative, path, snapshot, published=True)
            if evidence is not None and not retained:
                cleanup_empty_workspace(scope.child, job, workspace_dirs)
            emit("playlist_progress", workspace=None)
            emit("playlist_progress", index=index, completed=completed, skipped=skipped, result=evidence)
        scope.check()
        emit("playlist_done", operation=operation, completed=completed, skipped=skipped,
             path=str(scope.child.root))
        return 0
    except PlaylistBusy:
        emit("error", code="playlist_busy", completed=completed, skipped=skipped)
        return 1
    except FileExistsError:
        emit("error", code="playlist_conflict", completed=completed, skipped=skipped)
        return 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError,
            subprocess.SubprocessError):
        emit("error", code="playlist_failed", completed=completed, skipped=skipped)
        return 1
    finally:
        locks.close()


def main():
    from spotdesk.process_guard import protect_worker

    protect_worker()
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        print(json.dumps({"event": "error", "code": "playlist_failed"}), flush=True)
        return 1
    return run_playlist(payload, sys.stdout)


if __name__ == "__main__":
    raise SystemExit(main())
