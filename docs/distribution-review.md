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
