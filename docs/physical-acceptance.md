# Physical desktop acceptance (M15)

Status: not performed. The controlled CI builds are not approved for distribution.
Use a fresh checkout and a local development build only, on a machine you own.
Do not upload the build or use real audio until dependency security review is
complete. Do not disable antivirus, Gatekeeper or other OS security controls.

## Before testing

Record the exact commit, OS version/build, native architecture, display scaling
and system language. Use a disposable user account or separate test machine and
an empty, non-sensitive destination. Do not clear existing SpotDesk data or
existing music. Verify minimum OS requirements separately; hosted CI on newer
systems does not validate Windows 10 or the oldest supported macOS.

Use the exact native CPython 3.13.17 version and a fresh virtual environment.
From the repository root, verify `git rev-parse HEAD` and record it. Use the
reviewed platform wheel lock; do not fall back to unhashed wheels if installation
fails. These commands are for the owner/developer, not end-user installation.

Windows x64 (PowerShell):

```powershell
py -3.13 -c "import sys, platform; assert sys.version_info[:3] == (3, 13, 17) and platform.machine().lower() == 'amd64'"
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -c constraints.txt -r requirements-build-windows-x64.lock
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe tools/build_probe.py
```

macOS ARM64 (Terminal):

```sh
python3.13 -c "import sys, platform; assert sys.version_info[:3] == (3, 13, 17) and platform.machine() == 'arm64'"
python3.13 -m venv .venv
.venv/bin/python -m pip install --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -c constraints.txt -r requirements-build-macos-arm64.lock
.venv/bin/python -m pip check
.venv/bin/python tools/build_probe.py
```

Stop on any command failure. The Windows application is
dist/SpotDeskProbe/SpotDeskProbe.exe; the macOS application is
dist/SpotDeskProbe.app. These are development builds, not installers, and
the local macOS signature is not notarization. Python is required for the
developer build, not for launching the resulting app. Do not distribute it.

## Phase A — local offline desktop checks (allowed before release clearance)

Disconnect the network before launching the freshly built application by double
clicking it in Explorer or Finder, with no terminal, redirected streams or Qt
offscreen override. Use a disposable user account. On a fresh managed setup,
verify that the consent window is visible, no console appears, and cancellation
exits cleanly. Do not consent to dependency downloads in this phase. A source
GUI launched separately with the virtual environment and `python -m spotdesk`
can be used offline to check the UI, settings, keyboard and themes; it does not
establish frozen startup, worker or managed dependency correctness. Record the
actual default destination; the current code uses Music (or home), whereas the
product specification calls for Music/SpotDesk if available. Do not create the
directory merely to preview it. No real media, provider requests or untrusted
cover images in this phase.

## Phase B — remaining acceptance checks

Setup network/reuse and authorized audio checks are deferred until the relevant
security review allows them. A local fixture is not live provider validation.
A build on a host with Python installed does not prove a launch without Python;
repeat on an appropriate clean test environment when available, without uploading
the binary. Record each host's result independently.

| Test | Expected |
|---|---|
| Fresh start / setup | Visible native window, consent before dependency transfer, no console or administrator prompt, cancel without starting app |
| Setup retry / reuse | Clear failure with offline connection; retry succeeds after reconnect; second launch verifies local generation without download |
| UI / accessibility | Italian and English, system light/dark, keyboard navigation, scaling and long metadata; no clipped critical controls |
| Preview | Valid public track, album, playlist and artist; invalid/unavailable links are clear; no audio before authorization |
| Authorized audio | Real external-source matching, all supported formats, paths/tags/cover when available; confirm rights before downloading |
| File safety | Unicode paths, existing files, verified duplicates, conflicts, removed/disconnected destination; no unintended replacement or deletion |
| Playlist | Add only missing entries, preserve removed audio, relative M3U8 and repeat/reorder |
| Queue | Add while working, progress truthful, cancellation stops children, retry only failed, completed audio preserved |
| Background | Native tray, hide/restore, explicit Quit, no jobs => exit; notification delivery depends on OS settings |
| Local settings | Restart retains selected defaults and language; history can be cleared without deleting audio |
| Updates | Explicit check only, no automatic asset transfer; no public stable release is valid until one is approved |

For each row mark PASS / FAIL / NOT TESTED and describe the actual behavior.
Record failures with sanitized screenshots or logs, without account details,
private URLs or personal paths. Test only content you have permission to
download. If a security warning, unexpected process or write outside the
destination occurs, stop and report it. Do not mark the entire OS supported
based on one host. The owner must report physical results; CI cannot provide them.
