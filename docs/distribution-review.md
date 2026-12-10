# Binary distribution review (open)

SpotDesk's original source remains MIT. No binary distribution is approved yet.
The diagnostic onedir builds import third-party code into a combined executable
and include native libraries. The installed package list alone is not evidence
of what was actually bundled.

## Review evidence

Run the native packaging probe. Its audit reads the embedded PYZ, the pinned
PyInstaller build tables and the physical output directory. It reports file
attribution against installed distribution records, declared license metadata,
candidate notice paths and unresolved entries. Missing or ambiguous ownership
must be investigated manually; metadata is not the license text. The executable's
bootstrap entries, Python standard library/runtime, Qt frameworks and plugins,
and vendored/transitive native libraries need separate review. No binaries are
uploaded by this workflow.

## Windows inventory finding

Run 48575723163, job 149255574411 (commit 94f941a), passed the smoke
and inventory checks: 3,623 PYZ modules and 176,298,965 bundle bytes.
It exposed accidental native dependencies from the runner's installed
MySQL (libcrypto-3-x64.dll, libssl-3-x64.dll) and Temurin JDK
(api-ms-win-*.dll and ucrtbase.dll). These are not approved sources.
Restrict the Windows build search PATH, reject unmatched native files
outside the Python and System32 roots, and smoke-test without the
runner's application PATH. This is a provenance gate, not license clearance.
Windows 10 and later provide UCRT as an OS component; still review any
redistributed runtime libraries and their actual provenance. See
https://learn.microsoft.com/en-us/cpp/windows/universal-crt-deployment
and https://doc.qt.io/qt-6/ssl.html .

The inventory also confirmed bundled pykakasi 2.3.0 (GPL-3.0-or-later),
Mutagen, Unidecode and Apache-2.0 components. PySide6 and Shiboken wheel
metadata declare LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only, but the
audit found only the commercial license reference among their candidate
license files. Obtain the actual applicable open-source texts and source
provenance before distribution. spotapi and spotipyFree also require
review of their actual license texts. Both architectures were subsequently audited successfully in run 48576743970 (commit e13d808).

## Corrected native build evidence

Run 48576743970 (e13d808), Python 3.13.17, PyInstaller 6.22.3:
- Windows job 149259205682: smoke and audit pass, 3,623 PYZ modules,
  67 attributed distributions, 335 unattributed entries (including Python
  stdlib), 165,739,781 bytes. No unmatched native files outside approved roots.
  MySQL and Temurin DLLs are absent; Python's own OpenSSL, SQLite, libffi and
  MSVC runtime files still need exact license/provenance review.
- macOS job 149259206208: smoke and audit pass, 3,603 PYZ modules,
  66 attributed distributions, 374 unattributed entries, 224,210,886 bytes.
  Unattributed native libraries originate in the Python framework, including
  OpenSSL and ncurses. Qt Core, Gui, Network, Svg and Widgets are present on
  both targets, with QtDBus additionally present on macOS; inspect plugins too.
- No missing TOC entries on either platform; no artifacts were uploaded.
- Foundation checks at 377f122: Windows pass (24 executed, 1 skip);
  macOS job cancelled, not a test failure or pass.

The audited Python distribution names and versions are retained in
audited-distributions.json. The separate license-evidence workflow collects
notice candidates and PyPI release source links with hashes without rebuilding
or uploading the app. It records new installation wheel origins; these hashes
cannot retroactively prove the prior binary's wheel hashes. Source links are
candidates, not legal clearance. Inspect the exact Qt and native components
separately. Upstream PySide 6.12.1 source is listed at
https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/
and must be matched to the actual wheel and Qt module builds.

## Known licensing questions

- spotDL 4.6.0: MIT upstream, preserve upstream notice.
- Mutagen 1.48.1: GPL-2.0-or-later; Unidecode 1.4.0 also declares
  GPL-2.0-or-later. These may impose copyleft requirements on the combined
  distribution. Do not label the frozen bundle MIT-only.
- Qt/PySide6/Shiboken: inspect actual Qt modules, wheel license texts,
  third-party notices and LGPLv3/GPLv3 conditions. Verify the applicable
  source and replacement/relinking obligations, including the macOS layout.
- PyInstaller: bootloader exception does not override dependency licenses.
- Python and bundled native libraries: inspect their exact build provenance
  and license notices, including any bundled cryptographic libraries.
- FFmpeg/FFprobe and Deno are not provisioned or bundled by this diagnostic
  build. Review their exact binaries and all applicable licenses, source
  obligations and integrity verification separately before adding them.

A possible zero-cost path is to distribute a GPLv3-compatible combined
binary while retaining the MIT license on original SpotDesk source. This is
a candidate, not an adopted distribution license or a compliance finding.
Confirm compatibility of every included component, and obtain owner approval
before deciding a combined distribution license. Avoid unnecessary dependency
replacement or engine forks.

## Release gate

Before uploading even diagnostic application binaries to public Actions:
1. Resolve the actual file/module inventory for both target architectures.
2. Review exact license terms and compatibility; resolve missing notices.
3. Include all required copyright and license texts. Provide corresponding
   source, including applicable build scripts and modifications, with equivalent
   access and any required installation/relinking information. Verify actual
   source availability for the distributed versions; a dependency pin alone
   is not corresponding source.
4. Review archive layout, binary integrity, signatures and platform limitations.
   Record the exact commit, versions and hashes. Do not publish a release
   without owner approval.

References:
- https://github.com/spotDL/spotify-downloader/blob/v4.6.0/LICENSE
- https://github.com/quodlibet/mutagen/tree/release-1.48.1
- https://github.com/avian2/unidecode
- https://doc.qt.io/qtforpython-6/licenses.html
- https://doc.qt.io/qt-6/licensing.html
- https://www.qt.io/development/open-source-lgpl-obligations
- https://www.pyinstaller.org/en/stable/license.html
- https://www.gnu.org/licenses/gpl-3.0.html
- https://www.apache.org/licenses/GPL-compatibility
