# SpotDesk

A free, open-source desktop GUI for the original [spotDL](https://github.com/spotDL/spotify-downloader) engine.

SpotDesk is in early development. A development UI is available; no installer or production-ready download workflow is available yet. The initial targets are Windows 10/11 x64 and macOS Apple Silicon.

Spotify links identify tracks and metadata; audio comes from external sources selected by spotDL, not Spotify itself. Use only for content you are authorized to download. SpotDesk is independent of Spotify and spotDL.

## Development

Use CPython 3.13 (native x64 on Windows, ARM64 on macOS).

Windows (PowerShell):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

macOS (Terminal):

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -s tests -v
```

Run commands from the repository root. Direct and transitive dependency versions are pinned using requirements.txt and constraints.txt, based on the matching Windows x64 and macOS ARM64 CI snapshots. The pins do not include artifact hashes; Python patch versions and system dependencies are not locked. The CI prints the resolved versions and checks the native architecture, Qt Widgets initialization and spotDL CLI startup without downloading audio.

The initial Qt candidate documents Windows 10 support and requires macOS 14.4 or newer. Actual minimum supported versions remain unverified. Native packaging and controlled downloader integration have been exercised in CI; external audio matching and automatic dependency provisioning remain unverified.

## Metadata worker (development only)

Run `python -m spotdesk.worker preview "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"` using the virtual environment Python. It returns JSON events and uses the upstream metadata-only path, without requesting personal credentials or downloading audio. The live smoke test is `python tests/live_preview.py`; it requires network access and is separate from the offline unit tests. Track, album, playlist and artist syntax is accepted, but service availability and completeness are not guaranteed. The worker currently handles one link per process. The development-only Qt preview bridge runs the metadata worker asynchronously and supports cancellation of the preview process. It currently discards worker stderr rather than retaining potentially sensitive logs. A separate development-only single-track audio download probe is available below. Process-tree cancellation and a minimal development GUI are implemented, with the limitations below.

## Download probe (development only)

The probe accepts a single authorized Spotify track and an existing destination directory. It requires FFmpeg on PATH (or an explicit executable via `--ffmpeg`); the upstream audio provider may also require Deno. Run it in a fresh Python process using `python -m spotdesk.download_probe --help`. Confirm that you have permission to download the actual matching external audio source before using `--authorized`. It creates a new isolated `spotdesk-probe-*` directory for each attempt, retains diagnostics/partial files inside that directory, and stages `result.<format>` only after a successful upstream result, actual container/codec inspection, canonical track URL and duration checks, full FFmpeg decode and file snapshot verification. MP3 with automatic bitrate is the default; `--format` and `--bitrate` select other supported options. It never uses existing destination files. Stage events reflect upstream callbacks, not elapsed-time percentages. The development GUI can invoke this probe; automatic source matching, external binaries and live audio downloads still require validation. Native process-tree cancellation has been tested with a synthetic FFmpeg operation. Unit tests mock the external audio download. The dedicated controlled integration workflow runs `python -m tools.check_download` with FFmpeg, FFprobe and Deno on PATH. It serves a generated WAV over loopback HTTP and exercises the original spotDL downloader, metadata, decoding and exclusive publication in all six formats, using fresh processes and substituting only Spotify metadata and source selection. Both native jobs passed in [run 48636619392](https://github.com/Giumag/spot-desk/actions/runs/48636619392); this does not verify external audio providers.

## Offline audio conversion probe

Run `python -m tools.check_conversion` in the development virtual environment with FFmpeg and FFprobe on PATH. It generates a four-second stereo WAV tone and exercises 17 upstream spotDL conversion combinations for MP3, M4A, FLAC, WAV, Ogg Vorbis and Opus. It checks codecs, duration, decodability, conversion callbacks, synthetic metadata including cover and lyrics, and read-only duplicate verification. Targeted WAV and M4A tag repairs compensate for confirmed spotDL 4.6.0 omissions only in new staged audio. Both native jobs passed in [run 48634070316](https://github.com/Giumag/spot-desk/actions/runs/48634070316). No external audio is retrieved. The dedicated CI workflow installs FFmpeg via the runner's package manager and logs the actual version. On macOS, the regular Homebrew FFmpeg 9.1 build failed Ogg Vorbis conversion because libvorbis was absent (run 48561910512); the workflow now selects ffmpeg-full explicitly. On Windows, the Gyan 9.1 essentials build passed all six conversions. These CI binaries are not release dependencies or a pinned installer design.

## Process-tree cancellation probe

The native process guard uses an isolated process session on macOS and a parent-owned kill-on-close Windows Job Object with explicit termination. A startup handshake prevents the worker from spawning children before the parent authorizes it. The offline unit test launches a protected Qt worker that spawns a real listening child on loopback; it checks that cancelling the worker also stops the child. On Windows, the test verifies the exact child's Job Object membership and waits for its native process handle to signal termination; on macOS, it checks that the listening child stops accepting connections. The development-only DownloadProcess controller now starts the download probe using the startup handshake and exposes stage and terminal events. An additional conversion CI test runs real FFmpeg on a synthetic signal and cancels it through this controller. Workspace identity, exclusive publication and interrupted playlist associations have additional regression tests. Recovery remains conservative and manual; release-build shutdown, external filesystem behavior and safe temporary-file cleanup still require validation.

## Development GUI

Run `python -m spotdesk` from the repository root, using the development virtual environment. Paste a public link, preview tracks, select one row (or analyze and select playlist rows), choose an existing destination and a folder preset, and confirm permission to download the matching external audio source. The UI exposes MP3 (automatic by default), M4A/AAC, FLAC, WAV, Ogg Vorbis and Opus. Supported lossy encoder rates are listed below. FLAC/WAV have no fixed lossy bitrate. Automatic is spotDL's encoder selection, not a quality guarantee; conversion cannot restore information absent from the source. The Windows/macOS development GUI runs the isolated worker, then attempts organized publication only after a successful terminal event and process exit. Conflicts block a new job or prevent publication; incomplete and cancelled results are not organized. The GUI is English-only for now. It does not implement a queue, automatic dependency setup, persistent preferences or background operation; closing during a job asks to cancel. [Foundation 48636619376](https://github.com/Giumag/spot-desk/actions/runs/48636619376) passed 101 tests (19 expected skips) and mocked GUI checks. Both native [controlled integration jobs 48636619392](https://github.com/Giumag/spot-desk/actions/runs/48636619392) passed real protected GUI MP3 playlist update/export, FLAC scope selection/download and single-track M4A download at 192 kbps, publication and duplicate verification. Only upstream metadata and source matching were substituted. External audio matching, frozen integration and minimum OS versions remain unverified. Run `python -m tools.check_gui` with QT_QPA_PLATFORM=offscreen for offline interaction checks with mocked network and worker results.

| Format | Conversion bitrate choices (kbps) |
| --- | --- |
| MP3 | Automatic, 96, 128, 192, 256, 320 |
| M4A/AAC | Automatic, 96, 128, 192, 256 |
| Ogg Vorbis / Opus | Automatic, 96, 128, 192 |
| FLAC / WAV | Not applicable |

These are encoder settings, not measured output bitrates. Lyrics retrieval is currently disabled; synthetic lyrics and cover embedding have been verified separately. Missing metadata is not fabricated.

## Destination planning (development only)

`spotdesk.paths` computes audio destination previews for automatic and manual presets, using preview metadata (including album artist and disc count). It supports filename/numbering choices and compilation grouping in the planner. `plan_paths` reads an existing root without creating folders or files and reports existing paths, case/Unicode collisions and redirected paths as conflicts. It rejects overlong destinations (conservative 240 UTF-16 units for the complete path) instead of silently truncating. The planner still reports existing files as conflicts. A separate read-only `spotdesk.duplicates.verified_existing_audio` helper verifies the canonical Spotify identity tag, actual container/codec, duration and full FFmpeg decode; the single-track GUI offers a separate Verify existing file action for an existing-path conflict. The check runs in a protected cancellable worker, and a successful result is reported as skipped without a download job. Invalid, inaccessible or unverified files must remain conflicts. The check is not proof of the audio's provenance and must run off the UI thread. The GUI previews the selected track's planned path and offers playlist presets only for playlist links. Expand Advanced naming options to choose the filename pattern, numbering, all track artists, or grouping by track artist instead of album artist. Playlist numbering is available only in playlist context. These controls are disabled during an operation. `spotdesk.playlist_update` is a read-only update planner: it takes previously associated paths for the same playlist ID, root and layout, rechecks actual audio, preserves incoming track order (including repeats), and reports existing, missing and conflicting entries. It renders relative UTF-8 M3U8 content only from resolved entries. The scoped development core in `spotdesk.playlist_scope` keeps a separate local JSON association for the canonical playlist ID, confirmed root identity, exact layout and audio format. The existing MP3 scope identifier is unchanged; other formats have separate scopes. Changing bitrate affects new downloads only, never replaces verified existing files. It uses a dedicated stable subdirectory for each scope, refuses unowned directories and invalid state, and rechecks audio before recording or exporting. Its M3U8 export preserves order and repeated tracks, refuses incomplete playlists and publishes without overwriting. The playlist GUI analyzes the entire returned list in a protected worker, displays per-row state and relative destinations, and lets the user select rows to update. The worker rechecks the confirmed plan, downloads each selected missing URL at most once in a fresh child process, and verifies both existing and newly published audio files. Use Analyze playlist again after an update, then Export M3U8 with a new filename when all returned tracks are verified. Known unavailable entries block export; the metadata provider may omit unavailable tracks. An interrupted or failed association can leave audio preserved but unassociated, which becomes a conflict on the next analysis. No automated adoption or deletion.

The download probe still writes its verified result inside the isolated job. The GUI captures the root identity and relative path at confirmation and calls `spotdesk.publication` only after a successful worker exit, never for a cancelled/failed operation. Windows uses directory handles denying delete sharing and an exclusive rename of the opened source with the absolute target name. macOS uses directory descriptors and `renameatx_np` with RENAME_EXCL and RENAME_NOFOLLOW_ANY, relative to the captured root. No copy fallback: unsupported filesystems fail. Job folders remain available for diagnosis; an error after the commit is not reported as success. The Linux link/unlink implementation is for development tests only, not a supported GUI target. These checks reduce filesystem races but are not a sandbox against hostile same-account directory moves or modification of job contents. Avoid modifying the destination during a job; external/network filesystem behavior and final native release validation remain required before distribution. Run `python -m unittest discover -s tests -p test_paths.py -v` and `python -m unittest discover -s tests -p test_publication.py -v` for standard-library tests.

### After an interruption or an unresolved file conflict

- Stop the operation and make sure all SpotDesk workers and any associated FFmpeg processes have exited before moving files. If termination could not be confirmed, do not clean the workspace yet.
- For playlists, use **Analyze playlist** again with the same destination, layout and format. Previously recorded files are decoded and verified again; select only missing entries to resume. A file published just before an interrupted association write is preserved but appears as an unassociated conflict, not a verified skip. Export remains blocked while an entry is unresolved.
- Inspect the exact conflicting path shown in the preview. If you choose to retry an unassociated track, first preserve the existing file in a separate folder outside the playlist scope, using a unique name and without overwriting anything. Then analyze again and select the missing track. The application does not automatically adopt that file.
- The status message may identify the last isolated workspace. A `spotdesk-probe-*` directory can contain a verified intermediate result, partial audio, upstream cache or other files. Keep any result you wish to recover. A name prefix alone does not establish ownership. Only manually remove a workspace that you recognize as belonging to your finished job and have inspected; prefer the system Trash/Recycle Bin. Do not remove the whole playlist folder or the application-local playlist association records.
- There is no automatic crash recovery, directory scavenging or recursive deletion. If the destination is disconnected or termination or ownership is uncertain, keep the files untouched and reconnect/recheck before proceeding.


## Native packaging probe (not a release)

Use `python -m pip install -r requirements-build.txt` and `python tools/build_probe.py` from the repository root in the development virtual environment. The pinned PyInstaller and platform-specific build dependencies (from run 48567239355) build a native console onedir executable in dist/SpotDeskProbe. Run the executable without arguments for the development GUI, or with `--smoke` to check Qt Widgets, spotDL imports, frozen preview worker dispatch and protected download and verification worker dispatch without external audio access. The newly added verification dispatch still needs a frozen build test. The CI runs the binary outside the source directory. No installer, external-binary provisioning, signing or distribution artifacts are provided by this probe. Native package size and build-dependency resolution are recorded in CI.

## License

SpotDesk's original code is MIT-licensed. Third-party components retain their own licenses. The owner has approved GPL-3.0-only for the combined binary distribution, subject to a completed compatibility and corresponding-source review. No application binary is distributed yet. See [binary distribution review](docs/distribution-review.md). The native packaging probe now inventories the actual frozen bundle for that review; it does not upload binaries.
