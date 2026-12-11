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

The current candidate uses CPython 3.13 native, pinned requirements-build.txt,
and tools/build_probe.py. The Windows application is
dist/SpotDeskProbe/SpotDeskProbe.exe; the macOS application is
dist/SpotDeskProbe.app. These are development builds, not installers, and
the local macOS signature is not notarization. Python is required for the
developer build, not for launching the resulting app. Do not distribute it.

## Acceptance checks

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
