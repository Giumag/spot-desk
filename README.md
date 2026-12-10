# SpotDesk

A free, open-source desktop GUI for the original [spotDL](https://github.com/spotDL/spotify-downloader) engine.

SpotDesk is in early development. No installer or working download interface is available yet. The initial targets are Windows 10/11 x64 and macOS Apple Silicon.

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

The initial Qt candidate documents Windows 10 support and requires macOS 14.4 or newer. Actual minimum supported versions remain unverified. FFmpeg, Deno, engine integration and packaging are next steps.

## Metadata worker (development only)

Run `python -m spotdesk.worker preview "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"` using the virtual environment Python. It returns JSON events and uses the upstream metadata-only path, without requesting personal credentials or downloading audio. The live smoke test is `python tests/live_preview.py`; it requires network access and is separate from the offline unit tests. Track, album, playlist and artist syntax is accepted, but service availability and completeness are not guaranteed. The worker currently handles one link per process. The development-only Qt preview bridge runs the metadata worker asynchronously and supports cancellation of the preview process. It currently discards worker stderr rather than retaining potentially sensitive logs. Audio downloads, download-process-tree cancellation and the GUI are not implemented yet.

## License

SpotDesk's original code is MIT-licensed. Third-party components retain their own licenses. Distribution obligations will be reviewed before distributing binaries.
