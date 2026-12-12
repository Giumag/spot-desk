# Physical desktop acceptance (M15)

Status: preliminary Phase A performed on macOS and Windows (see records below); Phase B pending. The controlled CI builds are not approved for distribution.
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
actual default destination; the current code proposes Music/SpotDesk if the
Music parent exists, otherwise home. Do not create the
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

## Owner test record — macOS, 11 December 2026

- Revision: `0aca8609ee6ab2e11df429e3cb1087b5be320e93` (main after PR #35).
- macOS 27.2.1, build 26B131, arm64, Git 2.54.0. Local CPython 3.13.18 arm64, OpenSSL 3.5.10, pip 26.2.2. Different from CI Python 3.13.17; no downgrade or pin change. Display scaling and system language not recorded.
- Fresh checkout and venv, 72 reviewed macOS wheels installed with required hashes; pip check passed. PyInstaller completed, exit 0; bundle reported 138 MiB disk usage, executable arm64, strict deep codesign verification passed. Local signature only, not notarization.
- Existing personal account at owner request (65 QSettings keys reported; no app data directory before launch). Not a clean-user or clean-host test. No settings reset. Phase A only; no managed dependency installation or live audio/provider test reported.
- Frozen Finder startup: PASS, visible setup, no console or OS security warning reported. Consent prompt reported 96.9 MB. Cancel and close: PASS. Setup text clipped in dark mode (last line missing): FAIL, requires fix and visual retest.
- Source-mode GUI (separate from frozen app): Italian and dark appearance visible, MP3/automatic bitrate and Music/SpotDesk proposed, explicit create-folder action visible. Owner reported PASS for resizing, FLAC/WAV bitrate behavior, light appearance, keyboard navigation and closing. Critical actions required vertical scrolling in screenshots; improve compactness. No proof of clean defaults, folder creation, persistent settings, native tray, actual managed startup, minimum OS or Phase B behavior.
- No public executable or release. Windows physical checks are recorded below. This record is owner-reported physical evidence, not CI success for PR #36.

### macOS setup visual retest

- 11 December 2026: owner supplied a screenshot after the requested local rebuild of revision `336d2f94b6918cdd0b09b239b2eaea1bfc10d1c5`. English consent message fully visible in dark mode, including the final administrator-access sentence: PASS. No separate rebuild log or fresh cancellation report supplied for this retest.

## Owner test record — Windows, 11 December 2026

- Revision: `336d2f94b6918cdd0b09b239b2eaea1bfc10d1c5` (PR #37, before PR #36 integration).
- Windows 11 Pro 10.0.26300, build 26300, AMD64, Intel Core i7-10700; Git 2.53.0.windows.2. CPython 3.13.17 AMD64 (updated from 3.13.0), OpenSSL 3.5.9, pip 26.2.2. Display scaling and system language not recorded.
- Fresh checkout, clean tracked tree and venv; 73 reviewed Windows wheels installed with required hashes; pip check passed. PyInstaller 6.22.3 build exit 0; executable 21741719 bytes, entire bundle 157.17 MiB, build log elapsed approximately 93 seconds.
- Existing personal account; zero stored application settings reported. Presence of preexisting data directory not separately reported. Not a clean-user or clean-host test. No settings reset or managed dependency installation reported.
- Frozen setup screenshot: Italian consent fully visible in dark mode; 163.8 MB declared; owner reported PASS for cancel/exit, no console and no security warning on this host. No security bypass reported. No release-signing or SmartScreen reputation evidence.
- Source GUI screenshot: Italian, dark appearance, MP3/automatic bitrate, Music/SpotDesk proposed, explicit create-folder action. Owner reported PASS for resizing, FLAC/WAV bitrate behavior, light appearance, keyboard navigation and closing. Owner confirmed critical controls require scrolling at smaller window size, as on macOS. Compact layout remains an open usability issue. No clean-host, Windows 10, managed installation or live-provider acceptance established.
- No public executable or release; Phase B remains blocked by security/distribution review.


## Current owner-local installer acceptance (M16)

The earlier development GUI tests and controlled packaging/integration runs
remain evidence; do not repeat them solely because the review branch changed.
Use the existing native builders through one explicit entry point:

`python -m tools.build_probe --owner-installer`

Run from a fresh checkout of the reviewed M16 branch, with a native CPython
3.13 virtual environment and the matching hash-locked build requirements.
Prefer 3.13.17 (CI baseline); record a different local 3.13 patch version if
used. No dependency upgrade, runtime installation, or bypass is authorized.
Windows uses the already reviewed Mesa omission and NSIS central MSVC
staging. macOS uses the existing signed-local-bundle DMG builder. Existing
build/dist outputs are refused; no existing installation is replaced.
The previous Windows installer and DMG checks remain applicable to the
unchanged builders; this entry point and the actual new packages still
require owner acceptance.

Output: `dist/SpotDesk-Setup-Candidate.exe` on Windows or
`dist/SpotDesk-Candidate.dmg` on macOS. Record the exact commit, Python patch,
OS version and installer SHA256. Use a disposable user account or suitable
clean test environment. Do not install over an existing installation or
replace an existing app in Applications.

After building, disconnect the network for the first installed launch.
Check installation, shortcut/drag-copy, visible first-run consent window,
cancel/exit, no console, normal uninstall on Windows, and no security
warnings requiring a bypass. With missing central MSVC runtime, verify
the installer refuses and points to the official vendor; do not approve
a new runtime installation yet. A missing runtime or OS security refusal
is a recorded blocker, not a reason to bypass it.

The managed FFmpeg pins on main are still the earlier diagnostic vendor
builds. **Do not approve managed downloads or test live providers yet.**
The tested minimal FFmpeg recipe is not yet a retained, pinned runtime pair.
This offline installer test is independent of public corresponding-source
hosting and can run now; it does not count as complete managed setup,
live audio, or release acceptance. The final candidate will reuse the
same builders and actual safe managed runtime, then run the remaining
Phase B rows once on each physical platform. No public binary upload.
