# Binary distribution review (open)

SpotDesk's original source remains MIT. On 10 December 2026 the owner approved
GPL-3.0-only for the combined binary distribution, subject to complete license
compatibility and corresponding-source review. No binary publication is approved yet.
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
provenance before distribution. The exact Windows wheel notice for spotapi contains GPLv3; spotipyFree
contains an MIT license text. See the reviewed evidence below. Both architectures were subsequently audited successfully in run 48576743970 (commit e13d808).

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

## Reviewed Windows license evidence

Run 48578135515, Windows job 149264103572, artifact 16421375866
(commit cc58122): opened the actual ZIP and read evidence.json and
notice-candidates.txt. It contains 67 distribution records, 94 notice
candidates, 65 PyPI source candidates and two packages without sdists
(PySide6 Essentials and Shiboken). All 67 have at least one candidate notice.
The original artifact is available at
https://github.com/Giumag/spot-desk/actions/runs/48578135515/artifacts/16421375866
until its configured expiration on 17 December 2026.

- spotapi 1.2.8: its installed LICENSE is GPLv3, despite the missing
  metadata field. This reinforces the approved combined GPLv3 policy.
- spotipyFree 1.9.15: its installed LICENSE contains MIT terms.
- Mutagen and Unidecode: installed GPLv2 texts, with later-version grants
  reported by their distribution metadata. pykakasi contains GPLv3.
- text-unidecode: its license explicitly permits GPLv2+ as an alternative
  to Artistic License. Use the GPL-compatible option.
- PySide6 Essentials and Shiboken: the wheel files collected by the script
  contain only the commercial license reference; do not adopt commercial
  terms. The metadata offers open-source GPLv3 as an alternative.
- certifi contains MPL-2.0 material; preserve its applicable file-level
  terms and source access. Vendored setuptools components include LGPL
  notices. Review actual vendored modules, not only the parent package.
- The Python-level texts do not establish native or vendored dependencies'
  full terms. In particular, inspect curl_cffi (curl-impersonate and TLS
  libraries), Pillow (image codec libraries), pydantic-core (Rust crates),
  Qt plugins, Python's bundled native libraries and MSVC runtime.
- The macOS evidence job was queued at the time of this review.

## Source availability probe (review only)

The separate source-evidence workflow uses the verified Windows evidence
artifact and downloads each listed sdist, checks its SHA-256, and opens the
archive without extracting or executing code. It additionally checks versioned
source archives for Python 3.13.17, PySide/Shiboken 6.12.1, qtbase, qtsvg and
qtimageformats 6.12.1. The Qt imageformats sources are relevant because the
actual macOS bundle includes TIFF, WebP and other image plugins.
Qt base includes Core, Gui, Widgets, Network and DBus.
The workflow is a one-time diagnostic using an expiring evidence artifact,
not part of the production build. It publishes only a report and candidate
root-level license texts, not source archives or application binaries.
If rerunning after expiration, regenerate license evidence and update the
run-id in the diagnostic workflow to the new compatible run.

Archive availability and integrity do not establish that the source is
complete or corresponds to every native binary. Qt publishes SBOM guidance
at https://doc.qt.io/qt-6.12/sbom.html . Match build configuration, bundled
native libraries and source versions before distributing. GPLv3 section 6(d)
permits equivalent source access on another server with clear directions
next to the object code; the distributor remains responsible for availability.
Do not use expiring CI artifacts as the sole long-term source location.
Official archive references:
- https://www.python.org/downloads/release/python-31317/
- https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/
- https://download.qt.io/official_releases/qt/6.12/6.12.1/submodules/
- https://dev.freshports.org/devel/pyside6-tools/
- https://dev.freshports.org/graphics/qt6-svg/

## Verified source availability result

Run 48579358298, job 149268499483 (commit e12e63d), completed
successfully: all 70 archives passed SHA-256 and archive-read checks
(286,369,300 total downloaded bytes). Artifact 16420173475 was downloaded
and inspected. It contains source-availability.json and
native-notice-candidates.txt, including the missing GPLv3 and LGPLv3
license texts from PySide/Qt source archives. See
https://github.com/Giumag/spot-desk/actions/runs/48579358298/artifacts/16420173475
(expiration 17 December 2026).
Its ZIP SHA-256 is
b292833df388bcfa87681583a4f14dbf933fa738c0c4154985c59f7ce51791c0.

The unmodified GPLv3 and LGPLv3 reference texts in docs/licenses/ come
from Qt Base v6.12.1. They are for preparing notices for the eventual
combined distribution, not a change to the original MIT source license.
The source evidence is not a binary release or a complete corresponding-source
package. Remaining release gates are the actual Qt wheel build/SBOM, native
library versions and build provenance (including vendored code), notices for
those exact files, and equivalent durable source access. Freeze the reviewed
wheel hashes and Python runtime when producing a distributable build; a
previous build's hashes cannot be inferred. Retest the full frozen downloader
on authorized controlled audio, verify archive layout and checksums, and
review platform signing limitations before upload. FFmpeg and Deno are still
outside the package.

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

The approved zero-cost distribution policy is GPL-3.0-only for the combined
binary as a whole, with existing MIT rights to the original SpotDesk source
unchanged and all third-party notices and terms preserved. This approval does
not certify compatibility or authorize a release. Avoid unnecessary dependency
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
