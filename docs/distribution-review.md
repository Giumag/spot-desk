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

## Targeted native review — 10 December 2026

The macOS evidence job 149264103034 in run 48578135515 completed successfully.
Artifact 16421726440 was opened and its ZIP SHA-256 matched GitHub:
`3145d66bf8270232c238ec959cf6f88833fc867180a494cb1f22bf03a4f537a8`.
It contains 66 distributions and 90 notice candidates; PySide6 Essentials and
Shiboken have no candidate notices or PyPI sdists in this artifact. Compared
with the Windows evidence, only tzdata is absent, and 51 shared distributions
have identical wheel hashes. Both artifacts expire on 17 December 2026.
These wheel records concern the evidence installation, not previous binaries.

Exact upstream recipes reviewed (candidate source provenance, not proof of
the actual compiled binary or of redistribution permission):
- CPython 3.13.17 Windows: OpenSSL 3.5.9, libffi 3.4.4, SQLite 3.50.4.0,
  bzip2 1.0.8, mpdecimal 4.0.0, xz 5.2.5, zlib 1.3.1.
  https://github.com/python/cpython/blob/v3.13.17/PCbuild/get_externals.bat
  Source and binary dependency repositories: https://github.com/python/cpython-source-deps
  and https://github.com/python/cpython-bin-deps .
- CPython 3.13.17 macOS: OpenSSL 3.5.9, ncurses 6.5, SQLite 3.50.4, xz 5.2.3.
  https://github.com/python/cpython/blob/v3.13.17/Mac/BuildScript/build-installer.py
  Match runtime versions and source licenses to actual runner Python build.
- MSVC runtime redistribution is subject to Microsoft's license terms.
  https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
  Do not assume DLL origin or system-library status establishes redistribution
  permission. Resolve exact provenance and license, or provision the official
  runtime separately if permitted; do not simply remove required DLLs.
- curl_cffi 0.15.0 uses curl-impersonate 1.5.2, dynamic on Windows and static on
  macOS, with BoringSSL commit 673e61fc215b178a90c0e67858bbf162c8158993
  and additional native libraries. The 1.5.2 Makefile lists curl 8.15.0,
  Brotli 1.2.0, nghttp2 1.63.0, ngtcp2 1.20.0, nghttp3 1.15.0,
  zlib 1.3.1 and zstd 1.5.6; Windows uses its own build workflow.
  https://github.com/lexiforest/curl_cffi/blob/v0.15.0/scripts/build.py
  https://github.com/lexiforest/curl_cffi/blob/v0.15.0/libs.json
  https://github.com/lexiforest/curl-impersonate/blob/v1.5.2/Makefile.in
  https://github.com/lexiforest/curl-impersonate/blob/v1.5.2/.github/workflows/build-win.yaml
  This is historical evidence; the new curl pin requires fresh wheel/source review.
- Pillow 13.0.0 dependency recipe lists Brotli 1.2.0, freetype 2.14.3,
  harfbuzz 14.5.0, libjpeg-turbo 3.2.0, libwebp 1.6.0, libtiff 4.7.2,
  openjpeg 2.5.4 and other libraries. Read actual wheel SBOM and platform
  build recipes rather than assuming every listed dependency is bundled.
  https://github.com/python-pillow/Pillow/blob/13.0.0/.github/dependencies.json
  https://github.com/python-pillow/Pillow/blob/13.0.0/.github/workflows/wheels-dependencies.sh
- Rust dependency lock found at
  https://github.com/pydantic/pydantic/blob/v2.14.4/pydantic-core/Cargo.lock .
  Match pydantic-core 2.50.5 wheel build and feature set; the lock includes
  non-runtime crates, so it is not an exact list of linked components.
- Qt 6.12 SBOM guidance: https://doc.qt.io/qt-6.12/sbom.html .
  Obtain exact wheel/platform SBOM or equivalent build/attribution evidence.

### New blocking security finding

CVE-2026-111497 affects Brotli 1.2.0. The Python brotli 1.2.1 pin does
not fix separate copies of the native decoder in curl-impersonate or Pillow.
https://nvd.nist.gov/vuln/detail/CVE-2026-111497
https://github.com/google/brotli/releases/tag/v1.2.1

A candidate update to curl_cffi 0.17.0 was attempted in commit 2fa7f6e.
Its release notes explicitly confirm bundled Brotli 1.2.1 and its source
build script pins curl-impersonate 2.3.1. The standalone
tools/check_curl_runtime.py checks the loaded native libcurl's reported
Brotli version without network requests. This is a regression check, not a
full security audit. It is intentionally not run by the foundation workflow
while the known-incompatible security candidate is not installed.
https://github.com/lexiforest/curl_cffi/releases/tag/v0.17.0
https://github.com/lexiforest/curl_cffi/blob/v0.17.0/scripts/build.py
Windows foundation job 149279266273, run 48582353957, failed at dependency
resolution: soundcloud-v2 1.7.0 requires curl_cffi>=0.10,<0.16. PyPI still
lists 1.7.0 as its latest stable release. Do not ignore package metadata
or force an incompatible install. The former development constraints and
foundation workflow are restored exactly to retain the working baseline.
This does NOT fix the vulnerability or make the old wheel safe for public
distribution. The old audit/evidence remains historical. The new candidate
was not installed or tested. Resolve upstream compatibility or review a
minimal reproducible source-build fix before the next binary build.
https://github.com/Giumag/spot-desk/actions/runs/48582353957/job/149279266273
https://pypi.org/project/soundcloud-v2/1.7.0/

Pillow's maintainers acknowledge the bundled Brotli issue and have updated
the development branch, but the latest stable release remains 13.0.0 as of
this review. Do not rely on an unofficial prebuilt wheel. Obtain a verified
upstream fixed release or, if needed, build the exact upstream source with
a reviewed patch and documented native dependency recipes on both targets.
https://github.com/python-pillow/Pillow/issues/10337
https://github.com/python-pillow/Pillow/releases
Pillow is a release blocker until the exact bundled native decoder is shown
to be fixed or absent. No public application artifact is authorized. This is
in addition to the existing license and corresponding-source gate.

## Windows wheel provenance: candidate a1d0f0c

Run 48586004034, job 149292514972 passed Windows foundation checks (24
executed, one skipped) and the native curl version check. Actual libcurl
reported 8.23.0-IMPERSONATE, Brotli 1.2.1, curl-impersonate 2.3.1,
BoringSSL, zlib 1.3.1, zstd 1.5.7, c-ares 1.34.9, WinIDN, nghttp2 1.63.0,
ngtcp2 1.20.0 and nghttp3 1.15.0. Run 48586003844 passed controlled
integration on both architectures. This does not establish live SoundCloud
compatibility or frozen download behavior. The macOS foundation job is
not yet a pass.

Artifact 16422639638 was downloaded, opened and independently SHA-256
verified: 33132c088392d18a051a48f4ebe6c8220321cc91ea993aba61cb4488861eabc8.
https://github.com/Giumag/spot-desk/actions/runs/48586004034/artifacts/16422639638
It expires on 17 December 2026. pip-candidate.json records the actual
Windows installation, not the earlier frozen build. Selected wheel hashes:

- PySide6 Essentials 6.12.1 win_amd64: b5b31abbf2d5c64e8b756d81b198744ef62b0a3c47f0e33ca87523fdd369a9ea
- Shiboken6 6.12.1 win_amd64: 2f1946526681a6b18c5cb9bc3dd40c30d1eb1e074d5ae092ab05ecdd9b50b8ff
- curl_cffi 0.17.0 win_amd64: 4c3993c7df155d622869b82a56adb018440587fd3faffeaf8d01cc016d2e1357
- soundcloud-v2 1.6.2: d2f6928d7d2a4c439e64daae3cdb8b45d50bd41b12fa7a8b290c07dad04add18
- Pillow 13.0.0 win_amd64: 9dda0788a9932776a75d8bcc020076edc308ce2508b51f6739a45e3158b3fc42

PySide6's Windows CycloneDX SBOM describes a Release build (MSVC 19.44.35227.0,
CMake 4.3.2, build timestamp 27 November 2026), including Qt 6.12.1 bindings
with GPL-3.0-only among their licensing options. Its SPDX external document
references identify exact Qt native builds. GitHub upstream commit lookups
confirmed both the abbreviated commits and the matching v6.12.1 tags:
- qtbase 5af1a37e31a869cd6eb8a73d82e2c71a450e6634
  https://github.com/qt/qtbase/tree/5af1a37e31a869cd6eb8a73d82e2c71a450e6634
- qtsvg ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00
  https://github.com/qt/qtsvg/tree/ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00

This strengthens source-version matching for these Windows Qt modules.
The external qtbase SPDX document identifier carries SHA1
8c005e709e0bdb92e1bb0f0d78c1859853b1a342, and qtsvg carries SHA1
3592234ab66664c49b22a4747e745bea7dbb2a1f. Retrieve matching native SBOMs
or equivalent exact build records; PySide6's own SBOM does not enumerate
all Qt native third-party libraries. The qtbase SPDX identifier could not
be retrieved during this review. Qt imageformats plugin provenance and
macOS must still be resolved separately.

Pillow's Windows CycloneDX SBOM names PIL._imagingft as the optional
FreeType rendering extension, with dependencies FreeType 2.14.3 (FTL),
FriBiDi 1.0.17 (LGPL-2.1-or-later), HarfBuzz 14.5.0 (MIT), and raqm.
Runtime feature reporting confirms FreeType 2.14.3. The SBOM does not
mention Brotli, which does not establish its absence. Upstream issue
10337 connects the bundled Brotli decoder to FreeType/WOFF2; PR 10340
updates Brotli to 1.2.1 but is not yet a stable release.
https://github.com/python-pillow/Pillow/issues/10337
https://github.com/python-pillow/Pillow/pull/10340
A targeted option to investigate is excluding the optional Pillow font
extension and its exclusively associated native code from the frozen
diagnostic bundle, only if actual import/dependency tracing and tests
prove that SpotDesk's cover-art/metadata functions work and no vulnerable
decoder remains. This is not approved or implemented yet. Do not remove
Qt font rendering or downgrade Pillow merely to shrink the inventory.
Otherwise use a verified upstream fixed wheel or a reproducible patched
upstream build. No distribution clearance has been established.

## Native ARM64 candidate result and frozen follow-up

Foundation run 48586004034, attempt 2, macOS job 149304221283 passed
(24 tests executed, one skipped), GUI and CLI smoke tests and native curl
Brotli 1.2.1 / curl-impersonate 2.3.1. CI maintenance run 48589207334
confirmed a runner-acquisition cancellation and requested only the
macOS retry. Both platforms have now passed foundation and controlled
integration on candidate a1d0f0c. Live SoundCloud compatibility remains
unverified; these are not frozen or distribution tests.

ARM64 artifact 16425873281 was downloaded, opened, CRC checked and SHA-256
verified: 9b149337e0b13ed9787385730d3fffb246fe67fa5d8efc9abc6242fc83b3ae97.
https://github.com/Giumag/spot-desk/actions/runs/48586004034/artifacts/16425873281
The installed Pillow 13.0.0 wheel explicitly lists
PIL/.dylibs/libbrotlicommon.1.2.0.dylib,
PIL/.dylibs/libbrotlidec.1.2.0.dylib and
PIL/.dylibs/libfreetype.6.dylib. The vulnerable version is therefore not
merely inferred from an upstream recipe on macOS. Qt SBOM external
references identify qtbase 5af1a37e and qtsvg ce2d978 on macOS too;
their respective external document SHA1 values are
65290f9dfa9c6970efb2a47e7ee84d54615d499b and
5656724a4de17501735c7385759721435edc57f6. Native external SBOMs and
redistribution review remain incomplete.

An isolated follow-up branch probe/frozen-download at b4f40a6 starts from
main ce953da and uses the candidate pins. It tests a CI-only executable
with PIL._imagingft excluded, generated audio and JPEG served over loopback,
real MP3/ID3/cover byte checks, existing-file preservation and native curl
version inside the executable. Windows-only push run 48589675093 avoids
an extra macOS runner until the initial result is known. No app binaries
are uploaded. The regular entry point is not changed. Physical exclusion
is not proof of absence of statically linked decoders. Qt's bundled
FreeType recipe at v6.12.1 omits Brotli linkage and ftoption.h leaves
FT_CONFIG_OPTION_USE_BROTLI disabled; exact Qt build configuration still
needs verification. Pillow stable is still 13.0.0 as checked via upstream
releases on 10 December 2026.

## Frozen Windows evidence and targeted ARM64 follow-up

Native packaging run 48589675093, Windows job 149305767785, passed on
b4f40a66810830b8c556afbfcf23ce312dda11ca. The diagnostic executable (not a
release entry point) exercised real loopback audio download, MP3 conversion,
ID3 including exact JPEG cover bytes, JPEG decoding, completion events,
and preservation of a preexisting file. Frozen native curl reported
Brotli 1.2.1 / curl-impersonate 2.3.1. Physical Pillow files contained
_imaging, _imagingcms, _imagingtk, _avif and _webp; _imagingft was absent
and the import check passed. Frozen GUI and worker smoke tests passed;
no unexpected native paths outside approved Windows roots were found.
Bundle size 164789538 bytes before compression. Deno 2.6.0 and FFmpeg 9.1
were provided by CI, not bundled. The successful fixture does not test
live Spotify/source selection or full GUI worker download.

Both original Pillow SBOMs identify FreeType as a dependency of _imagingft,
not of the other extension modules. They omit the transitive Brotli
dependency; the ARM64 installed wheel explicitly includes Brotli 1.2.0.
https://github.com/python-pillow/Pillow/issues/10337
The successful Windows exclusion is evidence of a viable diagnostic
configuration, not a certificate of absence of vulnerable static code.
Mac native run 48590624690 targets 5afd327f1780134301b7bf3b2af4c0440fec97a4;
the only difference from the Windows source commit is the workflow matrix
on push, changed to macOS only because the connector lacks dispatch.
No Windows rebuild or binary upload. The current native run is not yet a pass.

The actual Windows frozen inventory records multiple MSVC runtime sources:
- CPython 3.13.17: VCRUNTIME140.dll (178616 bytes) and VCRUNTIME140_1.dll
  (50112 bytes), in the _internal root.
- PySide6: MSVCP140.dll (549176), MSVCP140_1.dll (27448),
  MSVCP140_2.dll (271672), VCRUNTIME140.dll (116024),
  VCRUNTIME140_1.dll (41272).
- Shiboken6: MSVCP140.dll, VCRUNTIME140.dll, VCRUNTIME140_1.dll,
  with the same sizes as the Qt copies; equal size is not hash proof.
- RapidFuzz: rapidfuzz.libs/msvcp140-a4c2229bdc2a2a630acdc095b4d86008.dll
  (575056 bytes). Renamed dependency; do not strip it or assume a centrally
  installed runtime satisfies its import name.
Microsoft's redistribution terms restrict distribution to licensed Visual
Studio users under the applicable license. Verify permission for exact
copies and GPL system-library treatment, or test a supported central
runtime provisioning route; no blanket redistribution clearance.
https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution

Qt 6.12 documentation identifies native SBOMs in the Qt Online Installer's
sbom directory. The exact Qt wheel external documents remain unretrieved;
attempts to access the Qt online repository index were unsuccessful.
Source tree attribution JSON exists at the verified qtbase commit,
but is not a substitute for matching platform build evidence.
https://doc.qt.io/qt-6.12/sbom.html

## Frozen ARM64 evidence (10 December 2026)

Native packaging run 48590624690 on 5afd327f1780134301b7bf3b2af4c0440fec97a4
passed on attempt 3 (job 149332485828), macOS 15.8.2 ARM64, Python 3.13.17.
The first two attempts did not acquire a hosted runner; CI maintenance
runs 48593807364 and 48597006977 requested the affected job only. No
additional Windows build. The final job passed dependency resolution,
native PyInstaller build, GUI/import and worker-dispatch smoke outside the
repository, bundle inventory, physical Pillow exclusion, and the controlled
frozen audio test. The onedir size was 219301539 bytes (before compression).
FFmpeg 9.1 and Deno 2.6.0 were external CI dependencies.

Frozen curl reported libcurl 8.23.0-IMPERSONATE, Brotli 1.2.1,
curl-impersonate 2.3.1, BoringSSL, zlib 1.3.1, zstd 1.5.7, c-ares 1.34.9,
AppleIDN, nghttp2 1.63.0, ngtcp2 1.20.0 and nghttp3 1.15.0.
The fixture passed loopback HTTP audio, upstream MP3 conversion, ID3 tags,
exact JPEG cover, terminal event and preservation of an existing file.
Neither Spotify access nor source matching was tested.

Actual Pillow extensions: _avif, _imaging, _imagingcms, _imagingtk, _webp.
Actual Pillow .dylibs: libavif.16.4.2, libjpeg.62.4.0, liblcms2.2,
liblzma.5, libopenjp2.2.5.4, libsharpyuv.0, libtiff.6, libwebp.7,
libwebpdemux.2, libwebpmux.3, libXau.6, libxcb.1.1.0, libz.1.3.1.zlib-ng
(all .dylib). The physical exclusion check found no _imagingft or
Pillow-local Brotli, FreeType, HarfBuzz, FriBiDi or raqm files; the frozen
import and JPEG checks passed. This is stronger evidence for the
diagnostic exclusion on both platforms, not proof of absence of vulnerable
static code or other native copies. Exact build provenance, Qt native
SBOMs, MSVC/RapidFuzz and corresponding sources/notices remain open.

https://github.com/Giumag/spot-desk/actions/runs/48590624690/job/149332485828

This result is for the isolated frozen fixture, not the current main GUI
organized-publication implementation or a release. Candidate dependency
pins and fixture changes are not merged. No public binary is authorized.

## Candidate dependency pair adopted for development

The development constraints now use curl_cffi 0.17.0 and soundcloud-v2 1.6.2,
matching candidate a1d0f0c. Both native Foundation and controlled integration
jobs passed on that branch (48586004034 and 48586003844); frozen fixture checks
also passed on Windows and macOS ARM64. Main now runs the existing native curl
Brotli regression check in Foundation and controlled integration. The latter
also exercises existing-MP3 classification using synthetic audio and FFmpeg.
These checks on main remain pending until its own CI completes. No temporary
trigger, frozen fixture entry point, or packaging exclusion is merged. This
is not distribution clearance: live SoundCloud matching is unverified, the
Pillow/Qt/MSVC/native provenance and corresponding-source gates remain open,
and the actual release configuration must be validated on both platforms.

## Current development validation (10 December 2026)

On main b629fc6f30134e38dec36993c48b005e6e4f6edd, Foundation run
48603616362 (Windows job 149356344873) passed 65 tests with 13 skips,
GUI interactions, CLI smoke and the native curl check. Controlled integration
run 48603616583 passed on Windows job 149356345852 and ARM64 job
149356346537: 11 duplicate tests, 6 playlist tests, 5 guarded-controller
tests including a real verified local MP3, and real upstream loopback audio.
Both native libcurl builds reported Brotli 1.2.1 / curl-impersonate 2.3.1.
ARM64 additionally passed 15 native organized-publication tests (2
platform-specific skips), including the symlink-swap test, and mocked-worker
GUI checks. The Windows false-missing regression was traced to differing
path-stat/handle-stat ctime values and corrected; the isolated diagnostic
run 48602368596 passed before the fix was integrated. These tests are not
full GUI download or live provider tests. No new frozen build or release
artifact was produced. All distribution gates above remain open.

https://github.com/Giumag/spot-desk/actions/runs/48603616362
https://github.com/Giumag/spot-desk/actions/runs/48603616583
https://github.com/Giumag/spot-desk/actions/runs/48602368596


## Playlist scope and root confirmation validation (10 December 2026)

Development main e17295505d42e2bdbd71b66e0fb7c02411df1e67 was integrated
via PR #1 after Foundation Windows passed (77 passed, 14 skipped).
Audio conversion run 48606931535 passed on both native platforms, including
the replaced-root test in the guarded controller. Main controlled integration
48607488009 passed on Windows job 149370361724 and ARM64 job 149370362341:
11 duplicate, 10 playlist planning, 6 scope, 8 probe and 6 controller tests
per target. The real generated MP3 scope test includes association, reload,
reorder/repeat, complete relative M3U8 and late-conflict preservation. Both
native curl checks and loopback upstream downloads passed. ARM64 native
publication and GUI interaction checks passed (15 publication passes, 2 skips).
Main Foundation 48607488188 also passed. The core is not yet a batch GUI,
and the root checks are not a lifetime filesystem lock or same-account
sandbox. No live provider, physical OS, frozen dispatch or release validation
was performed; the existing distribution gates remain open.

https://github.com/Giumag/spot-desk/actions/runs/48607488009
https://github.com/Giumag/spot-desk/actions/runs/48606931535
https://github.com/Giumag/spot-desk/pull/1

## Exact desktop build evidence — 11 December 2026

The native candidate packaging run 48778522300 tested merge commit
6eaa68ad9acabdab3bfc54167bfd2e067098d78e and published only JSON evidence.
Both downloaded ZIPs passed independent SHA-256, CRC and embedded JSON hash
checks. Windows: 73 wheel inputs, 1,185 file entries, 164,804,380 bytes.
macOS: 72 wheel inputs, 762 file/link entries, 150,258,214 physical file bytes.
Both reported Qt 6.12.1, OpenSSL 3.5.9 and SQLite 3.50.4.

- Windows: https://github.com/Giumag/spot-desk/actions/runs/48778522300/artifacts/16520097190
  JSON SHA256 798ffd9f8728eb68ba4b7fa44fb44d09d0e1cb97d474aa72f051d8179417343b.
- macOS: https://github.com/Giumag/spot-desk/actions/runs/48778522300/artifacts/16518274167
  JSON SHA256 89adbf3360f083fcb3fc807e7cb8be9e1ef2b2cdab465c6563bcc7ddbdb1d0cd.

The platform lock files preserve the exact observed wheel hashes in Git.
They are input identities, not a claim of bitwise reproducible output or
license clearance. The Windows MSVC DLL hashes differ across CPython,
PySide6 and Shiboken. RapidFuzz's renamed runtime hash starts with the
filename suffix a4c2229bdc2a2a630acdc095b4d86008; do not strip it or infer
redistribution rights. The full native and source/notice review remains open.
Both bundle inventories exclude optional Pillow font extension files; this
is not proof that all static native Brotli copies are safe.


## Targeted gate review — 11 December 2026 (M15/M16)

Main 4cd738ea1f0e8419ea52a0176c0e94fa7d349c99 was confirmed before this
review; no open PR existed. This is a document-only review, not new binary
validation or distribution approval. Retain the native test evidence from
PR #32 and the 74-pair OSV query (48780209043); neither establishes native
vulnerability coverage.

- FFmpeg: official stable remains 9.1. GitHub comparison of release source
  74e4393595cf2b5857f0da925c4e0dd74ea306e5 with release/9.1 candidate
  0cad0744d7b8346c4100412f72cf338f814862d9 shows 34 commits ahead, 0 behind.
  Changes include MPEG audio and ALAC decoding, CAF demuxing, HTTP and generic
  decoding; these deserve review because SpotDesk processes external media,
  irrespective of chosen output format. No zmq filter file appears in that
  comparison; do not infer CVE-2026-135733 remediation. The alternative
  FFmpeg-Builds Windows artifact is not suitable as a permanent setup pin:
  the upstream README keeps only 14 daily builds and the last build of each
  month for two years, and specifies Windows 10 22H2 as its minimum. A fixed
  digest does not prevent deletion of a release asset. Prefer a durable
  upstream maintenance release or demonstrably retained exact build with
  source/recipe evidence; require native 17-combination format validation on
  each changed platform before repinning. No build or pin change today.
  https://ffmpeg.org/download.html
  https://github.com/FFmpeg/FFmpeg/compare/74e4393595cf2b5857f0da925c4e0dd74ea306e5...0cad0744d7b8346c4100412f72cf338f814862d9
  https://github.com/FFmpeg-Builds/FFmpeg-Builds/blob/master/README.md
- Pillow: stable remains 13.0.0; upstream development recipes list Brotli
  1.2.1, and the 13.1.0 tracking issue targets January 2, 2027 (not a release
  promise). Do not install a prerelease or unreviewed wheel. Physical font
  extension exclusion remains a mitigation, not full static-native evidence.
  https://github.com/python-pillow/Pillow/releases
  https://github.com/python-pillow/Pillow/issues/10276
  https://github.com/python-pillow/Pillow/blob/main/.github/dependencies.json
- Qt: upstream has a specific Qt Network Brotli CVE-2026-111497 advisory;
  the public advisory excerpt references 6.12.1 for HarmonyOS, not proof
  of the actual Windows/macOS wheel linkage. The December QXmlStreamReader
  CVE-2026-131915 advisory excerpt recommends 6.12.1 or later for Qt 6.11
  users. Full advisory pages were not retrievable in this review, so do not
  close either native gate based on search excerpts. At the verified qtbase
  source commit the FreeType attribution identifies 2.15.0 and FTL OR
  GPL-2.0-only; retain the FTL option and its notices if that library is
  included in a GPLv3 combined distribution. This does not identify the
  exact compiled native dependency or replace the missing platform SBOMs.
  https://www.qt.io/blog/security-advisory-cve-2026-111497-qt
  https://www.qt.io/blog/security-advisory-cve-2026-131915-qt
  https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/src/3rdparty/freetype/qt_attribution.json
- MSVC: Microsoft documents a central v14 runtime compatible with 2017–2026
  toolsets, subject to version/architecture and licensing constraints; it
  explicitly lists Windows 10 and 11. Test this as a possible alternative
  only after establishing rights and identifying how to satisfy RapidFuzz's
  renamed DLL import. Do not copy, rename or strip DLLs on assumptions.
  A direct vendor download does not establish that the exact copies currently
  bundled in our wheels may be redistributed. Owner license acceptance and
  any GPL compatibility assessment remain separate and unverified.
  https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist
  https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution

M15 can start with the owner's local offline desktop checks (see physical
acceptance); no untrusted audio, provider access or external native downloads
in that phase. No physical result has been reported. M16 remains blocked by
native security, complete applicable source and notice obligations, MSVC
rights, actual platform acceptance and final installer validation. No binary
upload, release, OS protection bypass or paid service is authorized. The
observed default destination in window.py is Music or home rather than
Music/SpotDesk; correct this separately with confirmation-time root creation
and path-safety tests, not by creating folders during preview.

### Windows RapidFuzz reduction (diagnostic evidence, 2026-12-11)

The pinned RapidFuzz 3.14.7 implementation supports a Python backend:
https://github.com/rapidfuzz/RapidFuzz/blob/v3.14.7/src/rapidfuzz/fuzz.py .
spotDL 4.6.0 calls the upstream `fuzz.ratio` via its cached formatter
wrapper. No replacement scorer or spotDL fork is introduced.

- [Comparison probe 48790873795](https://github.com/Giumag/spot-desk/actions/runs/48790873795):
  the reviewed Windows wheel was installed by hash; all nine native files
  were moved out of a disposable environment. All 289 synthetic score
  comparisons and associated rankings matched. The measured 2,890 score
  calls took 1.04 ms native and 12.76 ms Python on that runner.
- [Frozen probe 48793918864](https://github.com/Giumag/spot-desk/actions/runs/48793918864):
  a hash-locked Windows x64 onedir build after the same diagnostic
  exclusion passed physical inventory, application smoke, the original
  upstream formatter and worker IPC. No renamed RapidFuzz MSVC DLL or
  RapidFuzz native extension remained. The output was 158,634,337 bytes.
  Only text evidence was uploaded.
- The proposed maintained build uses PyInstaller module exclusions rather
  than altering installed wheels; Windows frozen entry points explicitly
  select the supported Python implementation. The smoke and audit require
  the scorer and the native exclusion. This differs from the disposable
  diagnostic method and requires its own CI result. Source mode and macOS
  retain the original behavior.
- RapidFuzz Python code remains subject to its MIT notices. This does not
  resolve the remaining Python/Qt MSVC copies, native source provenance,
  Pillow/Qt/FFmpeg security gates, real provider matching or physical
  desktop acceptance. No binary distribution is approved.

The Qt update lookup mitigation was merged in PR #35
(`0aca8609ee6ab2e11df429e3cb1087b5be320e93`): explicit
`Accept-Encoding: identity`, rejection of unexpected response encodings
and bounded response processing. Native loopback checks passed on Windows
([48790580136](https://github.com/Giumag/spot-desk/actions/runs/48790580136))
and macOS ARM64
([48790604655](https://github.com/Giumag/spot-desk/actions/runs/48790604655)).
This is application-path mitigation, not proof of a patched native Qt
library.


## Targeted M16 native evidence (11 December 2026)

Qt Network 6.12.1 was inspected on the exact hash-locked PySide6 Essentials
and Shiboken wheels, without packaging or external media. The controlled
HTTP loopback probes both advertised only gzip/deflate by default, passed
the identity control and returned the valid Brotli response unchanged.
Neither Qt Network binary contained the case-insensitive ASCII string
"brotli" or imported a separate Brotli library directly.
- Windows x64 [48820882966](https://github.com/Giumag/spot-desk/actions/runs/48820882966),
  job 150109068492, probe eae09b7986874f005e797761a88d9d6f62b5a1c5:
  Qt6Network.dll 1,753,912 bytes, SHA-256
  95736d63efbe7a83af21c48302ee943e3b3b81e06da218c42e6db0d1ceeaa9c9.
- macOS ARM64 [48822663037](https://github.com/Giumag/spot-desk/actions/runs/48822663037),
  job 150115439486, probe 49aab417854f9cfafaefe0dfd11c8df5b7b36ae7:
  QtNetwork 3,440,888 bytes, SHA-256
  e1f43bf7c68e86f4a934982874570a21d58251e7242accd4eb565c47f729a1ba.
These observations support the existing Qt update mitigation; they do not
prove all linked or statically embedded components safe. Keep the identity
request and reject unexpected compression. Obtain actual native SBOMs and
match the framework build to the wheel and frozen inventory before clearance.

The central MSVC diagnostic [48795969781](https://github.com/Giumag/spot-desk/actions/runs/48795969781),
job 150021098680, used five Microsoft-signed System32 libraries version
14.52.37029.0 after moving ten app-local copies out of disposable output.
The highest observed private runtime was 14.51.36247.0 (CPython); Qt and
Shiboken copies were 14.44.35211.0. Frozen startup and guarded IPC passed
and five runtime libraries were observed loading from System32.

The separate [vendor identity probe 48824400020](https://github.com/Giumag/spot-desk/actions/runs/48824400020),
job 150121569416, commit 5d1c109d937868f092a2f7ce7cf90ae2421f9ac1, downloaded
but did not execute the official x64 redistributable:
- Microsoft permalink: https://aka.ms/vc14/vc_redist.x64.exe
- Observed resolved path: https://download.visualstudio.microsoft.com/download/pr/abe25094-a33b-4d5d-8ada-f9e2e1bdd7a0/7ACA0477C32519E54D888102ECF02495C8C05F83D61858A73BF75958DDC29835/VC_redist.x64.exe
- Version 14.52.37025.0, 18,863,152 bytes, SHA-256
  7aca0477c32519e54d888102ecf02495c8c05f83d61858a73bf75958ddc29835.
- Authenticode Valid; signer Microsoft Corporation, timestamp Microsoft
  Time-Stamp Service. The probe deleted only its temporary download.
- The vendor package exceeds the observed local DLL versions but is slightly
  older than the previously tested System32 runtime. It is not the exact
  tested runtime, not an approved production pin, and its URL retention is
  unverified. No install or system runtime change was performed.
- Microsoft explicitly restricts redistribution to licensed Visual Studio
  users and applicable terms. Direct vendor provisioning is a candidate
  approach, not automatic license or GPL compatibility clearance.
  https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist
  https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
  Review rights and terms and test on a clean disposable Windows target;
  never downgrade or remove a shared system runtime. Owner decision required
  if provisioning demands administrator privileges. No public binary.

FFmpeg stable 9.1 and Pillow stable 13.0.0 remain the reviewed candidates;
no pins changed. The Qt native SBOM, all applicable source/notice obligations,
Pillow/FFmpeg security gates, clean-host installer, minimum OS validation and
physical Phase B remain unresolved. No release authorization.


## Remaining Qt provenance check (11 December 2026)

Qt's public documentation describes SBOM output specific to native build
configuration and platform:
https://doc.qt.io/qt-6.12/sbom.html .
The Qt for Python 6.12 release announcement explicitly states that SBOM
documents were not ready for that release:
https://www.qt.io/blog/qt-for-python-release-6.12-is-here .
This statement concerns the 6.12 launch, not proof of absence of all
metadata in the 6.12.1 wheels. The actual reviewed 6.12.1 binding SBOMs
contain external Qt document references (recorded above). No matching
native documents were obtained in this follow-up. Do not equate an
unrelated Online Installer SBOM with a wheel build unless its external
document checksum and build identity match.

Microsoft's current supported redistributable documentation includes
Windows 10 and 11 and requires a runtime at least as recent as the
build tools. Redistribution rights remain subject to license terms:
https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/
https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
. Direct acquisition from Microsoft remains a candidate; no production
installer pin or OS support claim is authorized from this evidence alone.


## FFmpeg filter applicability evidence (11 December 2026)

Upstream still lists FFmpeg 9.1 (20 November 2026) as the current
stable release; Pillow 13.0.0 remains stable. No release pin changed.
https://ffmpeg.org/download.html
https://github.com/python-pillow/Pillow/releases

CVE-2026-135733 concerns insecure default binding by the opt-in zmq/azmq
filters. The published upstream fix is commit
d3f2940e0eac5288c040f5b04e264692b6c61cd4, confirmed by its commit
message and changes to libavfilter/f_zmq.c and doc/filters.texi.
https://security-tracker.debian.org/tracker/CVE-2026-135733
https://github.com/FFmpeg/FFmpeg/commit/d3f2940e0eac5288c040f5b04e264692b6c61cd4

Re-read original native candidate logs, without fetching or executing
another binary:
- Windows Gyan 9.1 Essentials, run 48763546287, job 149909338086:
  ffmpeg and ffprobe configuration explicitly includes --enable-libzmq.
- macOS Martin Riedl 9.1 build 1795207104, run 48764495693,
  job 149912605308: neither ffmpeg nor ffprobe printed configuration
  declares --enable-libzmq. This is not a native filter inventory.
- Reviewed the exact spotDL v4.6.0 spotdl/utils/ffmpeg.py argument
  builder: no filter graph by default, arbitrary ffmpeg_args only if
  supplied. Its config defaults ffmpeg_args to None. SpotDesk's
  download_probe.py supplies format, bitrate and verified FFmpeg path,
  with dependency_runtime.downloader_options supplying only managed
  yt-dlp JS runtime and FFmpeg location. The existing-audio verification
  in duplicates.py selects the input demuxer and first audio stream,
  whitelists pipe and emits null; no zmq/azmq invocation there.
  https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/utils/ffmpeg.py
  https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/utils/config.py

These facts narrow the known CVE applicability for the ordinary SpotDesk
conversion and verification paths; they do not prove all transitive
yt-dlp invocations or untrusted media handling safe, or remove vulnerable
code from Windows FFmpeg. Do not mark the CVE fixed or perform a live
vulnerable-filter test. The next candidate must have verifiable patched
source or verified absence of the affected component, durable provenance
and successful native format/integration checks. Other FFmpeg native
security issues remain separate. No real provider trial or distribution
clearance.


## Frozen artifact correlation (11 December 2026)

Windows Pillow 13.0.0 native linkage probe 48832443772, job 150150170768,
commit 2743913b822bbd40ffaa568778a2e80a7bbcaaa1, installed only hash-locked
Pillow and pefile. It inspected all eight native extensions, PE imports
(including delayed imports), exports and ASCII marker counts. FreeType
2.14.3 was reported by the installed wheel; only _imagingft contained
FreeType markers (six). No extension, including the positive control,
contained the tested Brotli markers. Thus a negative string scan is
demonstrably not proof of no statically linked Brotli. Pillow 13.0.0
setup.py and winbuild/build_prepare.py show static FreeType with Brotli
enabled and explicit linkage in _imagingft:
https://github.com/python-pillow/Pillow/blob/13.0.0/setup.py
https://github.com/python-pillow/Pillow/blob/13.0.0/winbuild/build_prepare.py

Downloaded both text-only build evidence ZIPs from native packaging run
48828588631 (PR #39 head 0f14a07, recorded merge checkout
5b3d8971bfececbea1fa78685ba0cdb8c8538a36); independently matched the ZIP
SHA-256 values returned by GitHub.
- Windows artifact 16545673134, SHA-256
  467ed65eb0ef7b793ec509ddd5286b936c7fd6db8d204a961ddf82839d742751.
  All five retained Pillow native modules match the diagnostic wheel
  byte-for-byte (_avif, _imaging, _imagingcms, _imagingtk, _webp);
  _imagingft is absent. Qt6Network.dll also matches the Windows loopback
  diagnostic exactly (95736d63efbe7a83af21c48302ee943e3b3b81e06da218c42e6db0d1ceeaa9c9).
- macOS artifact 16545832136, SHA-256
  d957191e9167e742365fdd002153ec15790fd860329ae9ebc221075aeb061ceb.
  Actual .app has five Pillow native extensions and thirteen Pillow dylibs;
  no Pillow font-related files or Brotli dylibs. The actual ARM64 QtNetwork
  framework binary is 1,705,952 bytes, SHA-256
  105e5012d289e98eabf9e59c45c61ccb506f8c9617769d4f5b81faadf90c826c,
  different from the original multiarchitecture wheel framework. Do not
  claim byte identity on macOS; thinning and local signing occur in packaging.
- Both reports expire 18 December 2026; this summary retains the identities
  rather than relying on expiring artifacts alone.
  https://github.com/Giumag/spot-desk/actions/runs/48828588631

These strengthen the existing mitigations; native source/provenance and
release clearance remain open. No binaries uploaded or dependencies repinned.

## Native installer diagnostic — 11 December 2026

PR #41 was squash merged at 8fbfc8212b5676c03bc13f7173daccf26cf729e7.
Native packaging run 48833593087 tested merge checkout 4ff6520490e5555fe04985fda2fd9418c31a9ad9:
Windows job 150165734422 verified embedded icon sizes 16/24/32/48/64/128/256,
macOS job 150165731156 verified the ICNS resource, ARM64 architecture,
local signature and actual app Pillow exclusions. Both passed guarded
worker smoke checks. No runtime changes or release approval.

Windows per-user installer branch probe/m16-windows-installer, head
5f17a50b4888a254d6ab0a6e358a8a78eadf61fb:
- Initial run 48835261807 compiled and verified the installed payload and
  Start menu shortcut but failed in the diagnostic Python script (case of
  SYSTEMROOT in a copied environment dictionary).
- Corrected run [48836099836](https://github.com/Giumag/spot-desk/actions/runs/48836099836),
  job 150163164427, passed. Exact Inno Setup 7.1.1 vendor x64 compiler
  installer, SHA-256 8a5a6711c3766a6e5fb74f280ba0e3551e719ce94538d901fdbd1f8f9920b3f0,
  was size/hash checked and Authenticode Valid (Pyrsys B.V.). Compilation,
  silent Italian per-user installation, all payload hashes, Start menu
  shortcut, frozen imports and guarded worker dispatch passed. Uninstall
  removed tracked payload and shortcut and preserved both unrelated
  sentinel files (inside and outside the installation).
- Generated diagnostic installer 68,375,811 bytes, SHA-256
  83371540c05a423ce2b515e1be21217ab9a8decd2d746da2eadabd1e05a1470e.
  No binary uploaded. Compiler setup file version output was 0.0.0.0;
  version identity is based on the verified upstream release asset.
- This is a disposable Windows Server 2022 runner, not clean Windows 10/11,
  interactive standard-user acceptance, upgrade coverage or approval of
  app-local MSVC redistribution. The diagnostic x64compatible setting
  also permits emulation; it is not the final platform restriction.

Inno Setup 7.1.1 license and README were read at the exact upstream tag:
https://github.com/jrsoftware/issrc/blob/is-7_1_1/license.txt
https://github.com/jrsoftware/issrc/blob/is-7_1_1/README.md
The license permits use and redistribution subject to preserving existing
notices and website addresses, accurate attribution and marking modifications.
The vendor explicitly offers free non-commercial use and requests commercial
users purchase a license:
https://jrsoftware.org/inno-setup/donate
https://jrsoftware.org/inno-setup/purchase
This is consistent with the current non-commercial zero-budget project.
The generated setup contains Setup/SetupLdr runtime code, not just SpotDesk
files. The upstream README identifies precompiled compression components
including LZMA decoders used by Setup and SetupLdr and 7-Zip decoder code
used by Setup. Review actual selected runtime components and applicable
third-party/Delphi runtime terms before production distribution; do not
infer clearance from the main Inno license alone. Keep installer tooling
and its notices distinct from the GPL-3.0-only combined application.
No production compiler pin or installer release is approved.

### macOS disk image round trip (11 December 2026)

The native ARM64 diagnostic branch probe/m16-macos-dmg at
831859959347c5848ca4342950dab699c429d4ba (based on main 8fbfc82)
passed [48837543263](https://github.com/Giumag/spot-desk/actions/runs/48837543263),
job 150173431263. The hash-locked application was built on macos-15.
The built-in hdiutil produced a compressed read-only HFS+ UDZO image,
verified its checksum, and mounted it at a disposable runner-owned path.
The mounted application matched the source inventory (file hashes, executable
bits, directories and symlink targets). The Applications shortcut was verified,
and ditto copied the app into a scratch Applications directory, not /Applications.
The image detached, the copied inventory matched and the unrelated sentinel
was unchanged. Local deep strict code signature, ARM64 architecture and
actual frozen imports and guarded worker dispatch all passed.
Image size 70,595,602 bytes, SHA-256
09aa1aa227ee3910e8ef3636094a09271745b14899e64307f0bfcaf0d85ebb8f.
No binary uploaded. No additional installer dependency, Gatekeeper bypass,
notarization or production image authorization. A real clean host drag-and-drop
and launch, minimum supported OS, quarantine handling and distribution review
remain open. The diagnostic is not a production installer implementation.

Both platform installer diagnostics have now passed; retain them on separate
probe branches until a production packaging decision. No need to repeat the
same diagnostics without relevant changes. Issue #43 tracks outstanding
Inno Setup loader/runtime terms, including the legacy LZMA SDK decoder with
LGPL/CPL linking exception (distinct from the modern public-domain decoder).
Native application security/provenance, MSVC rights, corresponding source,
notices and physical acceptance remain release gates. No public binary or
live-provider trial is authorized.


### Exact Qt native SBOM correlation (11 December 2026)

[Run 48844612652](https://github.com/Giumag/spot-desk/actions/runs/48844612652)
on probe/m16-qt-native-sbom at eb19b3fb79725ac40fb27778653757385bed3071
passed on both matrix entries (Windows job 150193472978; macOS job
150193472398). This is an upstream archive inspection, not an application
rebuild. The native SPDX documents were retrieved from the official Qt
online installer repository and matched to the four external-document
SHA-1 references already identified in the hash-locked PySide6 wheels.
The downloaded text-only artifact ZIPs were independently opened,
CRC checked and SHA-256 verified.

| Target | Module | External document SHA-1 | Retrieved document SHA-256 |
| --- | --- | --- | --- |
| Windows x64 | qtbase | 8c005e709e0bdb92e1bb0f0d78c1859853b1a342 | bdf74711244d6a6771e5971952caabee9b16a62d066b7493545e977cf1982474 |
| Windows x64 | qtsvg | 3592234ab66664c49b22a4747e745bea7dbb2a1f | 712c9e44a4974a843e3458538943d9cc21e9bc8d0bd7b355f9e4e9d721b1463a |
| macOS ARM64 | qtbase | 65290f9dfa9c6970efb2a47e7ee84d54615d499b | 6be4de3c2f27ec8837bb9195353a8c12f264d51a6a261449a96e67bcf31f0e73 |
| macOS ARM64 | qtsvg | 5656724a4de17501735c7385759721435edc57f6 | d1eb6efbc0b28f34fe1288170aa694d8ae217aa0a07a96f5f8bc3b0d0183e2d5 |

Reproducible retrieval coordinates (each archive contains
sbom/qtbase-6.12.1.spdx or sbom/qtsvg-6.12.1.spdx respectively):

- Windows index:
  https://download.qt.io/online/qtsdkrepository/windows_x86/desktop/qt6_6121/qt6_6121_msvc2022_64/
  package qt.qt6.6121.win64_msvc2022_64, version 6.12.1-0-202611180427.
  Archive suffixes qtbase-Windows-Windows_11_24H2-MSVC2022-Windows-Windows_11_24H2-X86_64.7z
  and qtsvg-Windows-Windows_11_24H2-MSVC2022-Windows-Windows_11_24H2-X86_64.7z;
  SHA-256 respectively 7e96dac9569f350c4e328be9f4a53ed18175ebfeec3e997cdd16832582ceb71e
  and a45551f4e5876ad1b2cd8d969967f78f5040f3c31cf9991892a3da130b8ee739.
- macOS index:
  https://download.qt.io/online/qtsdkrepository/mac_x64/desktop/qt6_6121/qt6_6121/
  package qt.qt6.6121.clang_64, version 6.12.1-0-202611180803.
  Archive suffixes qtbase-MacOS-MacOS_26-Clang-MacOS-MacOS_26-X86_64-ARM64.7z
  and qtsvg-MacOS-MacOS_26-Clang-MacOS-MacOS_26-X86_64-ARM64.7z;
  SHA-256 respectively e62976c77ce878b1aa04eac204a5e77eafe08cba7aae7fbf545f00b7df12978c
  and ea786535052c13deea2a54124572df363a5c29d4de0908995f13ce2130df3860.

The corresponding upstream module commits are qtbase
5af1a37e31a869cd6eb8a73d82e2c71a450e6634 and qtsvg
ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00. The exact document availability
gap for these two modules on both platforms is resolved.

All four complete SPDX texts contain zero case-insensitive Brotli matches.
The Qt Network DEPENDS_ON relationships identify Core, PlatformModuleInternal,
zlib and public suffix data/libpsl on Windows; macOS additionally identifies
system resolver and GSSAPI dependencies. The bundled FreeType 2.15.0
relationships identify zlib, libpng and font attribution records, not Brotli.
This independently corroborates the existing Qt binary/HTTP mitigation
evidence. It is not a proof of absence of every vulnerable component.
For example, the qtbase inventory includes bundled PCRE2 10.49, FreeType
2.15.0 (FTL OR GPL-2.0-only) and HarfBuzz 15.1.0; Windows identifies bundled
zlib 1.4 while macOS identifies system WrapZLIB 1.2.12 with license NOASSERTION.
The SDK also lists components not necessarily shipped by SpotDesk; correlate
with the actual frozen file/linked-code inventory before selecting notices
and source. Do not treat source download locations as complete corresponding
source or a blanket license clearance. Qt imageformats, other native
dependencies, source/build material, notices and security review remain open.

Text artifact ZIP SHA-256:
Windows (16554174467) 4c909d68db38cbe1bca5942a867767aa5f492bd293438349b6b013cee6cb5ecb;
macOS (16554384368) cb0af47ece3cbbae4ee7d5d05ac4686945d4268b2cf6061f9c44aeec240cf2a8.
The CI artifacts expire; use the recorded upstream coordinates and hashes
rather than assuming permanent artifact availability.

### MSVC vendor terms follow-up (11 December 2026)

The conservative candidate remains central Microsoft runtime provisioning,
not redistribution of app-local proprietary DLLs. The GNU GPL FAQ
(https://www.gnu.org/licenses/gpl-faq.html#WindowsRuntimeAndGPL) addresses
dynamic linking to the Windows runtime as a system library and advises
against distributing the DLLs with the program. Microsoft redistribution
permissions remain a separate question:
https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files

On probe/m16-msvc-license-terms, the vendor DOCX retrieval failed with HTTP
404 ([48844379561](https://github.com/Giumag/spot-desk/actions/runs/48844379561)).
The follow-up read-only extraction at cbb4d4c1e2858e3be47b9c207e9c544911ce2bae
([48844764427](https://github.com/Giumag/spot-desk/actions/runs/48844764427),
job 150194014851) verified the previously recorded exact 18,863,152-byte
Microsoft-signed redistributable and its SHA-256; WiX dark extracted its
attached MSI/CAB packages and bootstrapper UX metadata, but no embedded RTF
was found. The job failed its license-evidence assertion. Neither job
establishes permission to redistribute, install silently, or accept terms
for a user. No vendor executable was run, no runtime installed and no
SpotDesk package rebuilt. Inspect the bootstrapper license URL metadata
or obtain authoritative end-user terms before choosing a prerequisite
workflow; do not repeat the same RTF assumption.

### Central MSVC payload candidate and FFmpeg follow-up (11 December 2026)

- MSVC bootstrapper inspection at bd666907660c649bdde2293afe408af1a133ac4b:
  [48846104018](https://github.com/Giumag/spot-desk/actions/runs/48846104018),
  job 150198815670, passed. The exact signed vendor bootstrapper's UX
  metadata identifies https://aka.ms/VCRedistLicense and an interactive
  acceptance checkbox. The full terms document remains unavailable to this
  environment. Candidate design: separate direct Microsoft provisioning,
  interactive acceptance by the user, no private runtime DLL redistribution,
  no silent acceptance. No runtime was installed in this investigation.
- Windows runtime-free staging at 37f698f43bdfcb057f598daa8261eb3f94a10e3f:
  [48847087666](https://github.com/Giumag/spot-desk/actions/runs/48847087666),
  job 150202332584, passed. Nine synthetic tests passed. The actual staging
  excluded exactly ten allowlisted paths/hashes and verified 1,336 remaining
  inventory entries unchanged; the source bundle was preserved. Five
  Microsoft-signed MSVC DLLs, version 14.52.37029.0, loaded from System32
  during actual frozen GUI smoke and IPC checks. Retain the staging tool
  and tests, not the probe-only instrumentation or temporary workflow.
  This does not establish clean-host prerequisite installation, minimum
  compatible version, legal clearance, or installer acceptance.
- FFmpeg original archive evidence at 0353953303b5231479f6c363ba2a3ef18b80417f:
  [48846412955](https://github.com/Giumag/spot-desk/actions/runs/48846412955),
  job 150199925093, passed after correcting a manifest reader KeyError
  (run 48846375120). All three pinned archives matched. Text artifact
  16555836870 SHA-256:
  4982cd5d414d9541a008d5f49a772fce7dc587eabd0081f41e037d32db354df9.
  Windows LICENSE SHA-256:
  8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903;
  README SHA-256:
  693a04eb542211fceb84169b073578311c0fed751d716ff90806e0818c71e780.
  The GPLv3 license and build README list enabled filters and external
  library versions, including libzmq and a curl git snapshot. Upstream
  FFmpeg source commit 74e4393595cf2b5857f0da925c4e0dd74ea306e5.
  The macOS ZIPs contain binaries only, no license notices. Distributor
  API identifies FFmpeg build-script commit
  78d7b7d9ff77fe8442c727636c0386a8a23b6adf (2026-11-20):
  https://git.martin-riedl.de/api/v1/repos/ffmpeg/build-script/git/commits/78d7b7d9ff
  Metadata SHA-256 795ef619333f492be1415f0c819933e04b16ce18cfbf204a79d765fc09dffc7b.
  Provider reports signature verified; no independent PGP verification or
  exact build correlation. Source tree and corresponding sources remain open.
- Patched Windows Gyan snapshot candidate
  2026-12-10-git-3166f4523b, tested at
  9905dc29a863a0be4fa41025971ca9530a3fe911:
  [48847432887](https://github.com/Giumag/spot-desk/actions/runs/48847432887),
  job 150203571393, passed. Upstream comparison confirms ancestry of
  d3f2940e0eac5288c040f5b04e264692b6c61cd4. Reviewed f_zmq source and
  candidate filter help confirm the corrected loopback defaults for both
  zmq and azmq; no network filter execution. PE x64, version/configuration
  (no enable-nonfree), 17/17 offline conversion cases passed.
  URL: https://github.com/GyanD/codexffmpeg/releases/download/2026-12-10-git-3166f4523b/ffmpeg-2026-12-10-git-3166f4523b-essentials_build.zip
  ZIP 122343152 bytes SHA-256 eb37fd4baf0d7587a102d2f5d9805565c13b1cdcd557cd80c9894b317b28732e.
  ffmpeg.exe 112233984 bytes SHA-256 9c70a6410ba5e6c7de4e50381b472d5589f85320e9a10228a6764dae56c7611c.
  ffprobe.exe 112014848 bytes SHA-256 5be50f30d5dcad0c541648e1a475df0f3ec51b877000cd444c6439f498478a99.
  README SHA-256 ce69cedeaad63aa75ec4a99ec50b69868ce0a930a33e111271ac92e5abfbde3d.
  LICENSE hash matches the original. Do not repin main yet: the snapshot
  contains additional unreviewed development libraries including curl
  rc-8_24_0-3-38-g0a482d8287, and durable asset retention, complete
  corresponding source, other CVEs and managed integration remain unverified.
  Prefer a reviewed maintenance release or reproducible targeted build.
  Existing pins remain diagnostic only, not release clearance.

Pillow fixed stable version, Qt imageformats evidence, issue #43 runtime
terms, installer prerequisite flow, corresponding sources and physical
acceptance remain open. No public binary, release or owner runtime changes.

### Qt imageformats exclusion (11 December 2026)

- Official qtimageformats SDK archives and SPDX evidence retrieved on both
  targets in run [48850505760](https://github.com/Giumag/spot-desk/actions/runs/48850505760),
  after narrowing the package selector to exclude debug information
  (failed initial run 48850424905). Exact pinned PySide6 wheel checksums
  passed, but all five Windows and seven macOS SDK/wheel plugin pairs
  differed in raw SHA-256. No wheel imageformats SBOM reference located.
  Therefore the SDK SPDX files are not treated as exact wheel evidence.
  Windows archive SHA-256 5f757033000aba6f7e60b0886333c2baf8fd81b94be0f4d7bd48e4732b094612;
  macOS archive 3fb74cea5f8105f023082ddc0e4b62e6be5225cc431eab5a0c224f5a061cabd4.
  Text artifacts 16559035970 and 16557771102 remain temporary evidence.
- The GUI uses an SVG application icon, not Qt imageformats add-on
  decoders; audio metadata and artwork are handled by the audio stack.
  The pinned PyInstaller generated Analysis TOC is filtered before
  COLLECT/BUNDLE, removing only the enumerated optional plugins:
  qicns, qtga, qtiff, qwbmp, qwebp, plus qmacheif and qmacjp2 on macOS.
  A changed input inventory fails the build. Retain qgif, qico, qjpeg,
  qsvg and built-in PNG support. No installed wheel is modified.
- Native probe [48851197715](https://github.com/Giumag/spot-desk/actions/runs/48851197715),
  commit 76e20d3308f67dd9adf7ee71628b91d8b55226ff, Windows job
  150216786281 and macOS job 150216785577, both passed. Actual frozen
  window, icon resources, PNG/JPEG round trips, required image format
  enumeration and guarded worker IPC passed. Final onedir and macOS
  .app inventories contain only the four retained imageformats plugins.
  Windows payload 156917593 bytes; macOS .app physical files 148337724
  bytes (excluding links). Text evidence artifacts 16559825148 and
  16557577135. Local macOS code signing is not notarization.
- Adopt this exact scope in the regular diagnostic build and package
  checks. This removes the unmatched optional plugins from the intended
  distribution inventory; it does not establish full native provenance,
  cover every decoder in Pillow/Qt, or approve distribution. No provider
  trial, dependency change, installer publication or binary upload.

Pillow source recipes at 13.0.0 still connect the Brotli decoder to the
optional FreeType extension. The existing physical exclusion remains a
mitigation, pending fixed stable upstream wheels or sufficient exact
native build evidence. Do not equate absence of a marker with absence
of statically linked code.

### NSIS real payload and central MSVC preflight (11 December 2026)

- NSIS 3.13 solid zlib x86 Unicode stub candidate: synthetic per-user
  install/uninstall and exact source inspection passed in
  [48852516315](https://github.com/Giumag/spot-desk/actions/runs/48852516315),
  commit 4ca34c33aab0af9362eec8feef5455b4bea88e8e. Binary and source archive
  hashes, stub identity and source build details are recorded in
  [issue #43](https://github.com/Giumag/spot-desk/issues/43#issuecomment-7631327682).
  Use the zlib/libpng option, not the separate LZMA module.
- Actual Windows x64 frozen application, with the five optional Qt image
  plugins and ten exact private MSVC DLLs omitted, passed staged smoke,
  installer and uninstaller diagnostics in
  [48855594921](https://github.com/Giumag/spot-desk/actions/runs/48855594921),
  job 150232391410, commit 6cb04e974eaa6618ac86cfdf26a6bd97d4619a50.
  The initial run 48853998607 verified compilation, existing destination
  refusal and all 1,331 installed inventory entries, but failed at the
  installed smoke harness due to a case-sensitive lookup of SystemRoot
  in a copied environment dictionary. The corrected run passed that
  smoke and uninstall. All five required runtime DLLs loaded from
  System32; Qt image format round trips, spotDL imports, Python RapidFuzz
  and guarded preview/download/verification worker IPC passed. Exact-file
  uninstall preserved unrelated files in the root and a nested directory;
  the original staged payload remained unchanged. This is a fresh-folder
  disposable CI diagnostic, not upgrade handling, clean-host acceptance
  or authorization to distribute. The x86 installer stub carries an x64
  application; the stub and generated installer/uninstaller have only the
  reviewed Windows system DLL imports, not private CRT imports.
  Candidate executable SHA-256 37a592147069c8e7fc5a44161ba5657bdc3f2a24713dccca09de276967bc8c67;
  uninstaller SHA-256 23bf2f2b4c8dc0afa45370ea1326a9d12c9e5b101408b222304413832748e227.
- Read-only central MSVC prerequisite probe at
  def16aca323ca96c2cdd0be1a968c3bee18f4967 passed
  [48855781805](https://github.com/Giumag/spot-desk/actions/runs/48855781805),
  job 150233044646. All 26 synthetic decisions passed. Actual Registry64
  x64 runtime registration Installed=1, version 14.52.37029.0; five required
  System32 files each reported PE machine 0x8664, version 14.52.37029.0 and
  valid Microsoft signature. The conservative candidate threshold
  14.51.36247.0 is not a proven minimum compatible runtime. No installation,
  UAC, runtime modification or silent acceptance was performed.

NSIS is the preferred Windows installer candidate on this evidence, pending
owner approval of the replacement and a production implementation with
prerequisite UX, exact notices/source, update and conservative uninstall
checks (including redirected paths), and clean-host acceptance. Do not
promote the probe as a production installer. The Microsoft end-user terms,
missing-runtime provisioning, native security and corresponding-source
review remain release gates. Issue #43 remains open. No binary upload,
public release or additional dependency pin change.

### Windows installer decision (11 December 2026)

Owner approved replacing Inno Setup with NSIS 3.13 (solid zlib, x86 Unicode
stub carrying the x64 application). The source candidate in
`tools/build_windows_installer.py` stages the reviewed payload without ten
private MSVC DLLs, checks the exact vendor compiler and COPYING notice,
and generates a fixed per-user installation under LocalAppData/Programs/SpotDesk.
Native PowerShell commands verify x64 runtime registration, architecture,
versions and signatures before payload extraction; no execution-policy override
or runtime installation. Missing/invalid runtime stops installation and offers
the official Microsoft download page with user consent. Existing destinations
and redirected paths fail closed; uninstall enumerates known files, not a
recursive deletion, and checks for reparse points. Same-account concurrent
path modification is not a security sandbox. No upgrade or interrupted-install
recovery, shell registration, complete application notices, or automatic runtime
provisioning is implemented yet. No public binary is authorized. The native
workflow verifies the actual installed application without uploading a binary.

### Exact locked wheel notices and candidate payload (12 December 2026)

[48968552488](https://github.com/Giumag/spot-desk/actions/runs/48968552488),
job 150613844821, commit b2d3cd9bf0181809b0314b4ace522bb4ea14edb0,
PASS. Four synthetic tests passed (byte preservation, unsafe path refusal,
lock deduplication and download-origin validation). The Ubuntu review
downloaded 89 distinct hash-locked wheel archives (249546042 bytes) for
73 Windows x64 and 72 macOS ARM64 build inputs, sharing identical wheels
once. No wheel installation, module execution or frozen build.
Lock SHA256 Windows
72e23ec99c0dbddd29d0f50d5090d7d366ebde70856561648b638a9d901e957b;
macOS c23cb252fce0f89fc964baa1dede068f3c41ad8e2608f4820f3c26777229153a.
The 115 exact text candidates plus manifest were saved in text-only
artifact 16614626599, 286155 bytes, SHA256
27dd6eaa389918f356102f475b58346a5b9d61b762f0612d8614dc2cd963fa71.
Downloaded independently; CRC, complete entry set and every notice
size/SHA256 matched. Expiration 19 December 2026. This is review evidence,
not a public source offer or final application notice payload.

- Current curl_cffi 0.17.0 wheels contain only their parent MIT notice.
  Exact source candidate sdist SHA256
  31ee8500d06d6502ce1ec0b7ded1c5aa8e8f3401bbe37ccd78d6153d859d8f3c.
  Upstream scripts/build.py at v0.17.0 (blob
  1c63ff19898bfd7174e8710bdb4999f2d2d0455d) selects curl-impersonate
  2.3.1, with platform-specific linkage. Its parent MIT LICENSE is
  retained verbatim in docs/licenses/curl-impersonate-2.3.1-MIT.txt
  (blob 7475f58f66a4e4049d9518476de8447c9647b2eb). Still need the
  actual selected native library and transitive source/license evidence.
- Pydantic-core 2.50.5 wheels contain only the parent MIT license.
  Exact sdist candidate SHA256
  1e740886083ff95530d694e6a3f09ed914bcf92a496d16acd307c6c3484fc36d.
  The v2.14.4 pydantic-core/Cargo.toml blob
  3ee529b03cbb76210f23ea1fd19c61d83ae5fbcd declares PyO3 0.30.1,
  Rust 1.88 minimum, cdylib and fat LTO; resolve actual target/features
  and transitive license notices, not just Cargo.lock membership.
- Pillow 13.0.0 LICENSE texts are 78481 bytes Windows and 70307 bytes
  macOS; both include multiple native-library attributions. Preserve the
  complete per-platform text. Verify exact linked sources and existing
  optional FreeType exclusion separately; wheel inventory is broader than
  frozen inventory.
- PyInstaller 6.22.3 COPYING.txt is present in both wheels. Reviewed
  upstream blob d6caec5ab5778c36bd7e26d8d7a48eba1ac23dee specifies
  GPLv2+ and the bootloader exception, and Apache-2.0 for runtime hooks
  and additional runtime modules. Preserve full text, not just the
  exception or an MIT-only summary.
- The two macOS Qt binding wheels have no text notice candidate; the
  two Windows binding wheels contain only commercial license references.
  This confirms the prior notice gap. Do not select commercial licensing.
  Use the previously verified GPL/LGPL texts and exact native SBOM
  references above; the current wheel collector's text filter is not
  exhaustive SBOM discovery or a replacement for the prior Qt SBOM work.
- CPython 3.13.17 source LICENSE preserved verbatim in
  docs/licenses/CPython-3.13.17.txt (blob
  14603b95c2e23b5a4cd6ff93f50348d1817f7638). Not the complete set of
  native or embedded stdlib notices. The exact upstream Mac/BuildScript
  also specifies mpdecimal 4.0.1; Windows get_externals.bat specifies
  mpdecimal 4.0.0. Correlate actual target binary inventory before
  adopting notices and source archives.

A separate review-only notice assembly at 7a3bc4f4a52f12050926ca70babb4c3c11335aa0
reuses the existing wheel text artifact (no new wheel downloads), verifies
the two current locks and all selected notice bytes, preserves the original
texts, adds exact pinned reference licenses and emits per-platform
THIRD-PARTY-NOTICES.txt plus SOURCE-CANDIDATES.json. Commercial Qt
references excluded explicitly; source links are candidates only.
[48968854212](https://github.com/Giumag/spot-desk/actions/runs/48968854212)
is the targeted assembly check, including refusal of a changed lock and
notice. No change to production packaging or native dependencies yet.
Final native attribution, final source correspondence, retained FFmpeg
binary/source pair, MSVC and physical acceptance remain release gates.

Notice assembly result: run 48968854212, job 150614825977, PASS.
Both negative checks passed: mismatched lock and modified notice refused.
Text-only artifact 16614596307 (expires 19 December), 283454 bytes,
SHA256 b0676a2d6284ab5ffcad09225b9e2ff722fb748be258e3a57d52c3bb58caba6f.
Downloaded and independently checked CRC, exact four entries and
per-platform text identities:

| Target | Inputs | Wheel notices included | THIRD-PARTY-NOTICES.txt SHA256 | SOURCE-CANDIDATES.json SHA256 |
| --- | ---: | ---: | --- | --- |
| Windows x64 | 73 | 98 | 842a0413a6954118a169fb60f8301d215d17545347bdb379ef88e7d71e462803 | f606663de27acdf20bda5579dc0f939accdfee620316a3d93c8fee6fc524cf59 |
| macOS ARM64 | 72 | 97 | 027d2a074d72843ded3d6e841f9b9a59c23924b6080e583da4bded51dfb9cb9d | 5a14045d568a51cfd3674330fdd3c6a7585d12b2d28b3509f3a494461576aff6 |

Includes seven reference texts plus the target wheel notices, with
commercial Qt references deliberately excluded. No release authorization,
no installation, no production packaging modification. Do not repeat
these collection/assembly runs merely to reconfirm identical inputs.
Next focus: close actual native curl-impersonate and Rust dependency
attribution, then the native Qt/CPython/Pillow notice gaps using existing
exact build/SBOM evidence. Integrate approved final notice/source files
before freezing and signing the final application, not by modifying an
already signed macOS bundle. Verify the installer retains the final
notice files and source directions. Do not treat this review-only text
artifact as final materials.

### Native curl and Rust attribution evidence (12 December 2026)

[48970514639](https://github.com/Giumag/spot-desk/actions/runs/48970514639),
job 150620014331, commit d4dff1a86bbfcbe745f647b69c9aa3e7c7a10fd7:
PASS, four synthetic tests. The initial run 48970443535 failed because the
collector looked for an unmangled Windows wheel DLL name; the actual exact
wheel member is curl_cffi.libs/libcurl-impersonate-ae864b926b0a86bfa3b18a664407a1ab.dll.
The name was corrected using the existing wheel manifest, not an arbitrary
search or relaxed wheel hash. The corrected comparison returned equality.
No dependency execution, native compilation, installation or binary upload.

curl_cffi v0.17.0 resolves to ae03f3702678b76a2500746e1a5a7ccd1d7f6302;
its libs.json selects dynamic x86_64-win32 and static arm64-macos.
curl-impersonate v2.3.1 resolves to 98de20ee6b6ca6f755d59bc502f819079a3c94ac.
Its CMakeLists.txt blob ca3f86cd96d075514a7300e4fca0bbef3aba66e3 pins
the following source archives (SHA256 from the upstream recipe, not yet
independent source archive downloads):

| Component | Exact recipe version | SHA256 |
| --- | --- | --- |
| curl | curl-8_23_0 | d0605d5883124ef5ae64c6d2b307e1417c482b362583b57491fdf37d9a99a792 |
| BoringSSL | 156c7b75ae9b8c3b3f847acf264f17594c3859fb | 450e169b284697c6eafe523cb7679f4221fbe1a0993f773a566c33b188762844 |
| Brotli | 1.2.1 | 98d35d11a78dc453aebb7d10c3748f3f73ff78c8267c0dc697b8631f67bf7e8f |
| nghttp2 | 1.63.0 | 607b174554d22a828bc532d1d734fe0f729b5d5ed207f2f12e96a62e83f29c55 |
| ngtcp2 | 1.20.0 | 871ec97ad86803cf312901b0c393b0ee70163e25a87c9b2894d1234341ce4e97 |
| nghttp3 | 1.15.0 | c6c491a52804814098e446630e6efc459afc0d3da7952ffe6cbdc0b3f99b2b62 |
| zlib | 1.3.1 | 9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23 |
| Zstandard | 1.5.7 | eb33e51f49a15e023950cd7825ca74a4a2b43db8354825ac24fc1b7ee09e6fa3 |
| c-ares | 1.34.9 | 9364b70a12eb59a06830fb488d9357f90100dff0d98b23ea3593a183d43e6f2f |

The exact source recipe selects OS IDN implementations, not libidn2 on
Windows/macOS, and disables libpsl/libssh2. The release license collection
script cmake/CollectLicenses.cmake.in blob
699cc76991f94b6c921b1e6a53a997d3213b9cac lists the ten expected files.
Both actual release archives returned those ten notices. Their SHA256 values
match the publisher's asset digests from GitHub release metadata:

- Windows asset 674342648, libcurl-impersonate-v2.3.1.x86_64-win32.tar.gz,
  7114105 bytes, 22753b8eaeb2d69fa4272e0b8282106e6d411195e6515399a21767c26750a64c.
  DLL SHA256 ae864b926b0a86bfa3b18a664407a1abb71c31a30c317d938f8c88537d044e45
  equals the DLL in the hash-locked Windows wheel, not just its mangled name.
- macOS asset 674342639, libcurl-impersonate-v2.3.1.arm64-macos.tar.gz,
  13781871 bytes, dc0b272b75a6f16b1e6f36be18609d12f800d63ec6f9125027db49938360937e.
  Static library SHA256
  24d4123cf5efb0ade19ac80bf92aacacf3e4609cb0f860c2516b80ff6b8c1ee9.
  Static linking into the wheel extension cannot be established by a whole-file
  hash comparison; actual macOS linked-code identity is open.
- Nine dependency notice texts are identical between the two archives; their
  parent LICENSE differs. Preserve platform-specific originals rather than
  replacing either with the parent repository MIT text.

Pydantic v2.14.4 resolves to 1642a816171707dd8c58da6fff8061a59348402c.
The exact upstream pydantic-core 2.50.5 Cargo.lock (blob
885c0350027a9ccbfee4b9efce060ab774ecc284) is retained verbatim under
docs/licenses/pydantic-core-2.50.5-Cargo.lock. All 101 registry crate
archives were retrieved and checked against the individual Cargo.lock
SHA256 values (9609565 bytes total). 179 text candidates, no skipped
nontext candidate, one crate without a standalone notice: wit-bindgen-rt
0.39.0 (declared Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT).
The lock's only incoming dependency path is getrandom 0.3.3 -> wasi
0.14.2+wasi-0.2.4 -> wit-bindgen-rt. The upstream getrandom v0.3.3
Cargo.toml blob 371bc817b991b9d2bf84029487fc3c5dbcbae7fc restricts that
wasi dependency to wasm32/wasi/p2. This supports exclusion for normal
native targets, not proof of actual wheel features. Preserve evidence;
verify the exact wheel build target and Rust toolchain/stdlib notices
before final approval. The full lock is deliberately over-inclusive
and includes build-only/proc-macro/other-target crates.

Text-only artifact 16615172477, 412226 bytes, SHA256
aa89c2368d961ed545d544a771f74cbd6524bbf9f3a5267239d555489900e157.
Independently reopened in the review environment, CRC, full entry set,
all 199 notice size/hash values matched. Manifest SHA256
443b26d0fd724c144bf345e0ce92e9e8f506e529337799f692b5816f0afeeb18.
Expires 19 December 2026; no durable binary/source publication.

Extended platform notice payload [48970714938](https://github.com/Giumag/spot-desk/actions/runs/48970714938)
job 150620659792, commit 466f14c19dc671ee05f134482d80faf97b947c84, PASS.
Reused the exact previous base and native text evidence, pinned the input
manifest and four base file hashes, verified each notice before writing,
appended 189 native notices per platform (10 curl + 179 Rust), preserved
native source candidates. Both tampering checks refused altered native
manifest and notice before output. Text-only artifact 16614524234,
380237 bytes, SHA256
168b98a3f4111edb0214d0ffb8f94e26c947b7175950046a2a30953c5112169c.
Independently reopened; CRC, four entries and all four file hashes match:

| Target | THIRD-PARTY-NOTICES.txt SHA256 | SOURCE-CANDIDATES.json SHA256 |
| --- | --- | --- |
| Windows x64 | eb63bbb2af1c7b8943f70f783fb46ecf80a03baa2b302c8b2ad5ba29bc89e447 | ec9078ca51216825b35c6d506f78fe1feca90f895fb9eb43569e67fd7aa6816e |
| macOS ARM64 | 28167ac592ed1bb9e0dbc54f90d2704cca5555579cb58ab16f893808daba3cf2 | 7b5cb9fbdc5735a89d5b19693fed10101e69c07fbf1e612c70ab781e8d9ada9b |

No native rebuild and no production packaging modification. Do not rerun
these passed reviews solely to reconfirm identical evidence. Exact
corresponding sources, final runtime notice scope and final artifacts
are still open.

### Qt actual frozen module correlation and remaining software renderer (12 December 2026)

Reopened and independently verified the already-passed trimmed Qt
build evidence from 48851197715, commit 76e20d3308f67dd9adf7ee71628b91d8b55226ff:
Windows artifact 16559825148 SHA256
c107cc43d1f78b4ea08990a7addff1da504839475c676c49e6a1e87a1d0ff2f4;
macOS artifact 16557577135 SHA256
dc4d6a155fef6cd055e734b4b430919aa9ed95c1584329382c4047ec37420e83.
Both CRCs and recorded commit verified. Reopened the four exact Qt SPDX
documents recorded earlier (matching both artifact and per-document SHA256).
No additional Qt wheel downloads or builds.

The Windows frozen Qt modules are Core, Gui, Network, Svg, Widgets;
macOS additionally DBus. Each platform has 15/14 plugins respectively:
generic touch, SVG icon engine, GIF/ICO/JPEG/SVG imageformats, network
information, minimal/offscreen/native platform, native style and three
TLS backends; Windows additionally Direct2D. All 20 root module/plugin
names on each target resolve in the exact Qt SPDX package IDs.
Following explicit DEPENDS_ON relationships gave 73 Windows and 77 macOS
package IDs (including Qt internal build metadata and system dependencies).
This is an attribution review candidate closure, not a linked SBOM.
Relevant bundled libraries: PCRE2 10.49, FreeType 2.15.0, HarfBuzz 15.1.0,
libjpeg-turbo 3.2.1, libpng 1.6.59; Windows zlib 1.4; macOS system
WrapZLIB 1.2.12. More than the primary library texts are required because
Qt Core, Gui, Network and native platform plugins embed individual
attribution sources. The upstream qtbase commit 5af1a37e31a869cd6eb8a73d82e2c71a450e6634
and qtsvg ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00 remain the source candidates.
Collect exact qt_attribution.json/license files from these trees and
correlate with the retained target roots, not all optional Qt SDK tools.

New explicit distribution gap: actual Windows frozen inventory contains
_internal/PySide6/opengl32sw.dll, 20639544 bytes,
SHA256 f1bc949f81f758f4c22357cf157e30409caf104d3c6b7293c15bd27c79434b9b.
No matching Mesa/llvmpipe package appears in the qtbase/qtsvg SPDX inventories.
Qt's official 6.12 documentation identifies this DLL as its Mesa llvmpipe
software OpenGL renderer:
https://doc.qt.io/qt-6.12/windows-graphics.html
and describes deployment as conditional on application needs:
https://doc.qt.io/qt-6.12/windows-deployment.html .
Resolve exact version/build/source and notices, or validate a targeted
exclusion for the raster-only Qt Widgets app on clean Windows systems.
Do not remove the fallback merely to avoid licensing work. No code change
or compatibility claim for this DLL yet. CPython/Pillow native notice
correlation and final source pairing remain open.

### Windows raster-only diagnostic result (12 December 2026)

[48971803481](https://github.com/Giumag/spot-desk/actions/runs/48971803481),
job 150624077940, commit 46bccc184177d2502d484d3ca1b3bee405ea5881,
PASS. The exact opengl32sw.dll SHA256 matched the earlier frozen inventory.
Every remaining PE executable/DLL/PYD was checked for direct and delay
imports of that name before omitting it in the disposable build output.
Both native windows and offscreen Qt platform smoke tests passed, including
icons, PNG/JPEG round trips, spotDL imports, Python RapidFuzz, preview,
download and verification worker dispatch. 20639544 bytes removed;
1184 file records in the output inventory. Text evidence artifact
16615298987 SHA256 b56322600645f462c9875839a501066d1d4b39fdeda15f182831e3abd9dac4bf,
JSON SHA256 da9c8d8d1e53e09b4e0f1a9df203c5770913f5ffafade54709aec3ddcdc8348f.
PyInstaller reported missing optional test/emscripten modules
(annotations_test and js) but the actual smoke tests passed. No final
installer tested with this omission. Default packaging unchanged.
Candidate exclusion requires physical Windows acceptance, particularly
without usable hardware OpenGL; until then the default renderer's
corresponding source and notices remain unresolved. No publication.

### Exact Qt source attribution texts (12 December 2026)

[48974242528](https://github.com/Giumag/spot-desk/actions/runs/48974242528),
job 150631849291, commit 466b88b56b7153f73d1a45b86cd015de05eed2bd:
PASS. The first run 48974175142 stopped before source retrieval because
download-artifact placed ID-selected artifacts in per-artifact subdirectories.
Corrected the exact input paths; no integrity checks changed.

Reused all four verified SPDX documents and their existing 20 roots per
target. Checked the same 73/77 DEPENDS_ON closures, mapped each attribution
record to the exact source JSON path, entry index and identifier, read
Git blobs at qtbase 5af1a37e31a869cd6eb8a73d82e2c71a450e6634 and qtsvg
ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00 without building or executing
upstream code. Windows 47 and macOS 45 attribution records, 39 referenced
license text paths per target, no unresolved text path in this review scope.
83 unique files (original attribution JSON and license texts, plus explicit
FreeType FTL); text-only artifact 16615949350, 123226 bytes,
SHA256 d9f50281c31a1d71274bcf5835075155586c2deb7dd2701658a1fd1dd28b6fce.
Manifest SHA256 92dad4d55c98673e3faa52408bdb99d09f9854d25ad49a95e7e4077fb7eb3520.
Independently reopened; CRC, exact 84 entries, all 83 sizes, SHA256s and
Git blob IDs matched. Expiration 19 December 2026.

Preserve per-record copyrights and original texts, including Unicode,
PCRE2 exception, libjpeg IJG and BSD, FreeType's BDF/PCF/zlib notices,
and the Wintab permission statement. FTL selected as the review
candidate for the GPLv3 combination, with explicit FreeType attribution.
The upstream FTL text notes compatibility with GPLv3; do not select
GPLv2-only as the combined-work terms. Qt's Qtbase/qtsvg SPDX closure
is not exhaustive per-file license review or proof of final compiled
identity, and includes build/platform metadata. Binding and actual
corresponding source completeness remain open.

### CPython and Pillow native notice follow-up (12 December 2026)

CPython reference file docs/licenses/CPython-3.13.17-native-reference.txt
created at cf1b2b3264b980c67b3e3853fa555a832fd16103 and extended at
7e00e5fe3fbb243d57fa15add41e242d66a865ab (current blob
f1592165b190c355e64c2a47b15713af662071e4, readback matched).
Preserves eight complete source notice files plus four explicitly labelled
leading source copyright/license excerpts (Expat, Windows dependency
recipes bzip2/libffi/mpdecimal/xz/zlib/OpenSSL, macOS xz; SQLite,
HACL SHA2, _decimal, embedded libmpdec). Each exact source blob is recorded
in the reference. These are source candidates, not an assertion that all
runner binaries match the CPython.org recipe. The frozen inventories
confirm Windows libcrypto/libssl, libffi and sqlite3 DLLs and macOS
libcrypto/libssl and libncurses dylibs; statically embedded components
require separate source correlation. OpenSSL and SQLite runtime versions
were previously confirmed in actual builds.

[48974691914](https://github.com/Giumag/spot-desk/actions/runs/48974691914),
job 150633250264, commit b78487cac624662c9ce3767114fe62532238251a:
PASS. Retrieved the two exact macOS CPython recipe source archives from
their upstream URLs and verified the recipe SHA256 values:
- ncurses 6.5, 3688489 bytes,
  136d91bc269a9a5785e5f9e980bc76ab57428f604ce3e5a5a90cebc767971cc6.
  COPYING 1447 bytes, b2feb54f39529abe226f709a292584fde48a2e5721559fee417d2cdd51cb7cc1.
- mpdecimal 4.0.1, 316268 bytes,
  96d33abb4bb0070c7be0fed4246cd38416188325f820468214471938545b1ac8.
  COPYRIGHT.txt 1285 bytes, dba079e24a0286052f9f36a5e0b4f6cc95bc83ada657eb26bef8c0b6473f6512.
Text-only artifact 16617250319, SHA256
46eadc5efbe629d086d3546f860a6339788305197df1c7d0b548bbdae6adb35e,
manifest SHA256 f68f816184b2edbe9c653b3d1ea33b1a87a263aa30d26ddfe3387deb528344f3.
Independently reopened, exact entry set, CRC, sizes and SHA256s matched.
Both texts appended to the tracked reference. No new Python runtime build.

Pillow 13.0.0: reused exact platform wheel notice bytes already collected.
Windows LICENSE 78481 bytes SHA256
988ffe8ab3480b0f4e9a0ab2702bffd73d9fb6b47198043fb3ba101a62fac236;
12 native dependency sections. macOS LICENSE 70307 bytes SHA256
dda12a98c1979cf3d94df1cff45d27a4cb3f04a60c76f76902ac54cac03ec0ce;
21 native dependency sections. The macOS frozen inventory includes
Pillow libXau, libavif, libjpeg, liblcms2, liblzma, libopenjp2,
libsharpyuv, libtiff, libwebp/demux/mux, libxcb and zlib-ng; the original
macOS LICENSE has corresponding XAU, LIBAVIF, LIBJPEG, LCMS2, LIBLZMA,
OPENJPEG, LIBWEBP, LIBTIFF, XCB and ZLIB sections. Windows has the retained
_imaging, _imagingcms, _imagingtk, _webp and _avif extensions; static
dependency identity cannot be inferred merely from filenames.
Upstream Pillow 13.0.0 recipes read at blobs:
winbuild/build_prepare.py e158a4f0fb7f16348136e7fc486b4b357fe828bc,
.github/workflows/wheels-dependencies.sh 625e54c050b0d6e8bf05129ee6c2e342f2a24a47,
.github/dependencies.json 989997da27b88936a9b8a5955fa67bf9441ad45a.
Recipe versions include libjpeg-turbo 3.2.0, libavif 1.4.2, libwebp 1.6.0,
lcms2 2.19.1, OpenJPEG 2.5.4, libtiff 4.7.2, libpng 1.6.58,
xz 5.8.4, zlib-ng 2.3.3, libxcb 1.17.0; mac recipe builds libXau 1.0.12.
The existing _imagingft exclusion remains in force. Retain the full
wheel license texts (including optional components) conservatively;
notice presence is not proof of actual linked vulnerable code or its
absence. Final native source/version mapping and any patent terms remain
open. No dependency pins changed and no new Pillow build.

### Consolidated review payload (12 December 2026)

[48975081593](https://github.com/Giumag/spot-desk/actions/runs/48975081593),
job 150634577760, commit 4ec17044057559c351ef7a46e40c98caa14c1d33:
PASS. Reused the verified extended notice payload and exact Qt/CPython
text artifacts. Checked four base hashes, the Qt manifest and all 83
source blobs, and the tracked CPython reference Git blob. Verified that
both exact macOS archive notice byte strings are present in that
reference. Preserved Qt copyright records and license texts, selected
FTL as the candidate option, and added FreeType and IJG acknowledgements.
The earlier Pillow wheel notices remain unmodified. No additional
dependency downloads or builds.

Text-only artifact 16616897816, 508568 bytes, SHA256
6b7f3252d4b90ef9da7f10c0c7651054a98da30ad762060f918d05ace527c0fe.
Independent download: CRC, exact four entries and all four hashes match.

| Target | THIRD-PARTY-NOTICES.txt SHA256 | SOURCE-CANDIDATES.json SHA256 |
| --- | --- | --- |
| Windows x64 | 937ea24ec41ecbf649c0a9e3f322312fa0ce4ac8df97755a495a2d9559276305 | fb77437ab6b17dad9563ff0970cd7d20c80d35fb7bc162af7565cb143705a6e5 |
| macOS ARM64 | 01d362732c8c6c35f5cafc0dda46378ba2e097382cb4246d9e76c75fc0aa79a2 | 72ae03544446ad31341f9d40333778d8d33efcd56fe15ee4532da27120a4f9f9 |

This is the consolidated application review payload, not the final
installer notice payload or a complete corresponding-source offer.
Expires 19 December 2026. Preserve the review artifact before expiry;
do not repeat completed evidence workflows for unchanged inputs.
Next focus: close actual native/source mapping gaps and exact
corresponding-source packaging, choose final FFmpeg binary/source pair,
then integrate final approved notice/source directions before freezing,
and verify Windows/macOS physical acceptance. Mesa candidate exclusion
needs physical acceptance, or the renderer's own source/notice review.
No binary publication, pin changes, production packaging changes or
runtime installation authorized or performed.


### Native source retention and upstream build identity (12 December 2026)

- Curl: [48977326130](https://github.com/Giumag/spot-desk/actions/runs/48977326130)
  PASS, commit fb9e9a6ae3aad21a7df2381fed329f3771fe095c.
  Retained nine archives pinned by the upstream CMake recipe plus two
  exact Git recipe snapshots (curl-cffi and curl-impersonate).
  Initial run 48977149577 failed on the obsolete nghttp3 URL (404);
  the publisher's ngtcp2/nghttp3 release asset has the identical
  SHA256, so only the URL changed. No source hash or app lock changed.
  Artifact 16617069305, outer SHA256
  c7b32842a571b5594bdfb12a0e1429d03dbb3ce5703208ab474d62c3639155f3;
  inner 96731931 bytes SHA256
  c5ffebb5a4365526d3bec53adfda6b39a2889f860b98b30725eb7ea7e00dbb20.
  Independent ZIP readback verified all 11 payload sizes and hashes.
  Upstream curl-cffi release run 40266953136, macOS job 121391324941:
  exact download of v2.3.1 arm64 archive and clang
  -Wl,-force_load,tmplibdir/libcurl-impersonate.a when linking
  _wrapper.abi3.so. Publish job 121393983208 reports the cp310-abi3
  macOS ARM64 wheel SHA256 88cb5e34eb23eb2106711b06df68027209c72be709df239c6029345551e0acfd,
  identical to our lock. This establishes published build provenance
  and static linkage, not bitwise reconstruction of the static library
  from final linked machine code.
- Rust: upstream pydantic release run 44523393575, jobs 135557550200
  (Windows x64) and 135557550293 (macOS ARM64), PGO CPython 3.13,
  rustc 1.100.0 (0ef1bc386 2026-11-09); exact Rust commit
  0ef1bc386059596dada8fb65b50425aab2ea637a. The two build log
  attestation subject digests are d34c0d4dd4a318f2be788a60a972c3a1ed5da0155a7c06d6dd810dc5d60ad704
  and 639a51931869c0594d8723b2f529c547db1aa33dc9571d001dc205d896170c08,
  matching both locked wheels. The upstream release jobs succeeded;
  the overall run failed only at the subsequent Send tweet job.
  [48977788815](https://github.com/Giumag/spot-desk/actions/runs/48977788815)
  PASS, commit c5a5ba7a19780ed972854a1dd869ee0de0c5186a.
  Official versioned manifest SHA256
  3051e859570f64a8c5acb9d09e87425db52c7d97287c67e8f6d57d7d34ef9258,
  rust-src archive 5943864 bytes SHA256
  107afa7819b500c573b21a160b08f1a20bc2dfd99550717e1ffbbdb09da7ec6e.
  Both compiler distributions read only for exact published attribution
  files, including COPYRIGHT-library.html and all shipped LICENSES
  texts; no compiler binaries retained or uploaded. 28 notice files,
  plus the source archive and two manifest files. Artifact 16617339412,
  outer SHA256 a7f4fc0e6fee2b258c60901e054474ee26393f87c9950b3cab0ee328e93f0740;
  inner 38680271 bytes SHA256
  aac827e4fe9b201e6b39080b62a77dbc9608987ba86e9d8fc7c390d66dfe7569.
  All 31 payload sizes/hashes independently verified. Retain the full
  upstream library copyright/license set; no assertion that every crate
  in the separate Pydantic lock is linked.

Both source artifacts expire 19 December 2026; retain outside Actions.
No reason to repeat either source assembly for unchanged inputs.

### Physical acceptance gate — Windows raster candidate

The opt-in build_probe.py --raster-only reuses the already validated
Mesa omission (run 48971803481) on a fresh native Windows checkout only.
It refuses existing build/dist outputs, checks the exact renderer
hash and direct/delay imports, and validates that no other entry changes.
Default build remains unchanged. Use the existing NSIS builder to stage
the ten exact private MSVC DLL exclusions and produce an owner-local
review installer. No binary upload or public distribution. On a clean
Windows x64 host with basic display/no adequate hardware OpenGL,
confirm interactive launch, all three tabs, resizing, text/controls,
cover preview, light/dark theme, and exit. Confirm central MSVC
preflight with missing runtime (no silent installation), and normal
install/launch/uninstall on an eligible host with central runtime.
Do not override OS security or remove an existing installation.
Report OS/build/GPU driver, result and setup hash. This is the
required owner acceptance, not another CI smoke test. If the raster
candidate fails, retain the default renderer and resolve its actual
source and notices before shipping.

Remaining release blockers: native CPython/Pillow/Qt source mapping
and security review of actually retained components; final FFmpeg
binary/source pair including the actual linked toolchain input versions;
final notice/source directions integrated before freezing; physical
Windows/macOS acceptance (and authorized provider test if required);
explicit owner approval of release assets. No automatic release.
