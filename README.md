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

## License

SpotDesk's original code is MIT-licensed. Third-party components retain their own licenses. Distribution obligations will be reviewed before distributing binaries.
