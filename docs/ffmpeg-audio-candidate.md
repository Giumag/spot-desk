# FFmpeg audio candidate — native evidence, 12 December 2026

Diagnostic only. Existing managed pins on main are unchanged; no binary
publication or legal clearance. The source-pinned build avoids the known
ZMQ/FreeType/x264 concerns in the earlier vendor candidates, not every CVE.

## Validated configurations

- macOS ARM64 9f864a393c70097d26c32b6b4550c9923a782afa, run 48955259458,
  job 150571668196. ffmpeg 6575192 bytes SHA256
  dd49cd959d12d8503e016d832ae2cf7d9465807bf04d38edfbf12e59790c758d;
  ffprobe 6349288 bytes SHA256
  58265d6e97f839aea86dbe45cd3e2f7a662714d81a4f966f5fce06709c381d0a.
- Windows x64 6b469c09baf918b8574a66d568694ddb83e460e6, run 48958802883,
  job 150582955301. ffmpeg 8520192 bytes SHA256
  a4a7f888a1cbbd258e749fb98e1b3c7c335fa617094d9392167b248380787a6e;
  ffprobe 8302592 bytes SHA256
  4aef7fb5c20ae0b38483a6bc031480b1185a4260626440884a821d81cf62dfde.

Both passed 17 audio conversions, six container cases, six guarded
spotDL loopback cases, native and delegated HLS, rejection of an untrusted
local TLS certificate, and pinned Deno. Eight protocols only.
Positive trusted HTTPS was subsequently verified (see below); encrypted HLS is not verified. SecureTransport
is deprecated; no claim of TLS-version interoperability.

## Source and linking evidence

Run 48958621113, job 150582375178: source-only temporary ZIP round trip,
29947807 bytes SHA256 05e144ad00a5136bc6d9d8cb17a93ece15c94cb8ac5ffac44c070d9ad25edbbc.
Five original archives, ten notice files, exact recipe snapshots, FFmpeg PGP
signature verified. Archive deleted at job completion, not a durable source
location. It references Windows recipe 665dae0, before link-map instrumentation;
an eventual source package must include the actual final recipe.

Run 48958802883 linker maps:
- ffmpeg: 2095864 bytes, SHA256 c8ead81b1aaf042add84880f5e2aa1a0c141f4a9531d48a391bd684ef31f0411.
- ffprobe: 2045890 bytes, SHA256 30a77fa7d3e6028f9ec6b31ced24cf5953e8560f375110fb77749f63ec491cc8.

Selected inputs include libgcc.a, crtbegin.o/crtend.o, crt2.o, libmingw32.a,
libmingwex.a, libmsvcrt.a (UCRT imports and MinGW compatibility code),
libpthread.a and default-manifest.o; the full selected archive member and
input hash evidence is in the job log. Archive LOAD does not imply code
incorporation; libgcc_eh.a and libatomic.a had no selected members in the maps.
No selected libstdc++ archive was reported. Import libraries are not copies
of the Microsoft system DLL implementation.

Exact linked package families:
- GCC 16.2.0-7; review GPLv3 and applicable per-file GCC Runtime Library
  Exception 3.1, not a blanket exception for every GCC file:
  https://www.gnu.org/licenses/gcc-exception-3.1-faq.html
- MinGW CRT and winpthreads 14.0.0.r777.g38da246f8-2; review actual
  file-specific copyright terms, not just package metadata.
- Windows default manifest 20260815-1; package metadata declares public
  domain, exact source and recipe inspection pending.

Official source package references:
https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-libgcc
https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-crt
https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-winpthreads
https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-windows-default-manifest

Review signed exact-version source packages before final archive assembly.
A source package can contain only a recipe/patches and references to other
sources; availability is not a full corresponding-source determination.
Do not assume reproducible binaries: the observed rebuild hashes differ.

Next: exact runtime source/notice review; final native ZIP generation with
local managed-generation fixture; trusted HTTPS; durable source access;
overall application license/security/MSVC/physical acceptance gates.

## Signed MSYS2 source evidence

Run 48960392704, job 150588014260, commit 4fbb0ac: all four exact source
packages passed PGP VALIDSIG and TRUST_FULLY using the installed distributor
public key and trust database, signer 5F944B027F7FE2091985AA2EFA11531AA0AA7F57.
Archives (bytes; SHA256):
- GCC: 107231432; bdd1b2cd820cd67d38b42a174180bdd589b80b97af1a8b042d6c4da9176bac93
- CRT: 64539214; 21652f591b9a7230b89ff0635c86eb0c9fabb90fef31527325ccea2f357b5566
- Winpthreads: 64561635; 7d9ae822487749732b49471da08490e239f3d690ff23faf6e18fe4faa5913c7a
- Manifest: 1973; bed6d206e13c6ef0149f59fb7ed0a20c8665b8f39297247aded467860830f954
Exact PKGBUILDs were read, not executed. GCC metadata GPL-3.0-or-later
WITH GCC-exception-3.1 AND GFDL-1.3-or-later; CRT ZPL-2.1; winpthreads
MIT AND BSD-3-Clause; manifest custom Public Domain. These are package
metadata, not complete per-file terms. Nested source/license review and
durable hosting remain open. No need to repeat signature-only inspection.

Next native probe generates a ZIP from the actual candidate, uses production
installer and worker validation with a local-only substituted FFmpeg transfer,
real pinned Deno download, six controlled audio cases, verified reuse and
corruption refusal. No production manifest or published URL changes.

## Managed integration result

Run 48960674216, commit 2ade7abfee2406947acc74fa430f5aaf05c0dc00, both native
jobs passed. Real installer, Deno vendor transfer, six managed loopback
formats, reuse and corruption rejection/preservation validated. FFmpeg ZIP
transport was local only. No binary upload, no production pins changed.
- Windows job 150588937314, ZIP 6948916 bytes SHA256
  4610b3118ae1879183bba7b3d662a8e8d471a08f182f4430e07c6f73de54d6d0;
  ffmpeg 8520192 bytes 8ba28ea83cc21756154754412cbf366d7606030992578fc23bdb68399f47d05e;
  ffprobe 8302592 bytes 2dd21f07bbc1eebccbe260bcf2bfeafe64b8a76c0190c5cf31fa06db79395188.
- macOS job 150588937012, ZIP 5875367 bytes SHA256
  9176f7ad6cb9339dd6daa5e4307090cfceb4fce8a2fdb32920dc5cace0976cb9;
  ffmpeg 6575192 bytes c4c6b7caae35246841bd5ddd36f453682c8a1781049e5c73bb4ec00217728ede;
  ffprobe 6349288 bytes 3ca20f8e9c8cf61bbb8e7afdb16b7f3f45f7a921eef5efd661e5546f61a9442b.

Targeted next run uses CPython v3.13.17's immutable public test WAV and
checks both binaries' default HTTPS behavior against the same local bytes.
No trust overrides, live media providers or production dependency changes.
Rebuild needed because previous native binaries were discarded. Skip already
validated audio/managed matrices on this targeted run; full checks required
on final distribution artifacts.

## Trusted HTTPS result and source payload consolidation

Run 48962518106 at c9646ec61450f3ff819b0f81af4d8dee0bf017a4: both native jobs
passed the targeted HTTPS diagnostic. Windows job 150594764813, macOS job
150594764622. Both native binaries read the pinned CPython WAV with default
system TLS, identical local and remote ffprobe metadata and decoded PCM.
Reference SHA256 0c7b9ee51db4a46087da7530ade979f38e5de7a2e068b5a58cc9cc543aa8e394;
PCM SHA256 65ec0e77ab753cacc20f37a6c6b9987ca159044c0fddfc6053ceb8ce1d8ec31f.
This is one public source-code host; not all TLS versions/providers or encrypted HLS.
Prior native negative TLS, controlled audio and managed integration remain valid
for the same configuration. No additional exploratory native builds needed.

The next source-only assembly includes all four exact MSYS2 signed source
packages and detached signatures pinned to run 48960392704, checks the nested
GCC archive digest against its signed recipe, the embedded MinGW Git pack/idx
pairs for the exact CRT/winpthreads revision, and the manifest generator hash.
No recipe execution or source checkout. Collect actual license text candidates
and the exact managed/HTTPS build recipes in the temporary ZIP. This is not a
complete per-file license review, public hosting or a release. The eventual
artifact must have a matching complete source bundle and its own full validation.

## Exact runtime source assembly — PASS

[Run 48964056602](https://github.com/Giumag/spot-desk/actions/runs/48964056602),
job 150599674034, commit 7d6aa64ef9515fcecf6463db465fc84bc3777138,
completed successfully on Ubuntu 24.04 with CPython 3.13.18. ZIP round-trip:
266500877 bytes, SHA256
`64fa7404d83dcfc53a54c204f78d8bc654cfbd7fff547c38e1025f8f28574acc`.
Nine source archives, six detached signatures/key files, 23 notice candidates
and two recipe snapshots were recorded in the manifest (40 payload entries).
The FFmpeg PGP fingerprint matched; GPG reported TRUST_UNDEFINED, not a
certified web-of-trust identity. MSYS2 signatures were verified in
48960392704 and the new run matched the pinned archive/signature digests.
Nested GCC archive and five license files passed. CRT and winpthreads
contained the same exact Git commit 38da246f8b5ba7bf4a8c7f01fca63febd2de53a1
and tree 62edd24eac304543f4aca2379d82542b74aa72fd; connectivity passed.
The manifest generator digest matched the signed recipe; it was not executed.
No binary or source artifact was retained/uploaded.

Notice/recipe inventory from the actual manifest (the full source and
signature inventory and patch hashes are in the linked job log):

| Path | Bytes | SHA256 |
| --- | ---: | --- |
| `notices/ffmpeg-9.1/COPYING.GPLv2` | 18092 | `8177f97513213526df2cf6184d8ff986c675afb514d4e68a404010521b880643` |
| `notices/ffmpeg-9.1/COPYING.GPLv3` | 35147 | `8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903` |
| `notices/ffmpeg-9.1/COPYING.LGPLv2.1` | 26517 | `246041b6ecf9bc32d718a62c57877c78b5eb397b6467e74ed7ae2626ab189c30` |
| `notices/ffmpeg-9.1/COPYING.LGPLv3` | 7651 | `da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768` |
| `notices/ffmpeg-9.1/LICENSE.md` | 4352 | `e6dc72d5665a1ebd6dcc841de59278dad4ca77ecc47b03f1064a55c3e9ea8bb8` |
| `notices/lame-4.1/COPYING` | 25281 | `e64f9c5a18f56828c10a575df13ade641aa3af4512a7afe6c411256943b57aaf` |
| `notices/lame-4.1/LICENSE` | 503 | `5c1f8d44f1eacbea3e1c31ff6ee11a4e1690ccbed4ee4af16de3b6eb61dc69a8` |
| `notices/libogg-1.3.6/COPYING` | 1466 | `d2ab5758336489da61c12cc5bb757da5339c4ae9001f9bb0562b4370249af814` |
| `notices/libvorbis-1.3.7/COPYING` | 1470 | `ec1815db59fcd302846df949d7424876cb2e2dc5ed1606c5fb0b36787b1cf43a` |
| `notices/msys2/crt/COPYING` | 2326 | `99a69660981156c21336fdb5661f89341b013c94e4bf9e1c7467b4745718397f` |
| `notices/msys2/crt/COPYING.MinGW-w64-runtime/COPYING.MinGW-w64-runtime.txt` | 12155 | `1db8da07b436c68833c0673ffee3d9fcb2526047f3820b81661865dfedc79a1f` |
| `notices/msys2/crt/COPYING.MinGW-w64/COPYING.MinGW-w64.txt` | 5905 | `f38e6194bd3bfa1b654f118e5acefe0aead437bbe669eee43957ccc65a7127f1` |
| `notices/msys2/crt/mingw-w64-libraries/winpthreads/COPYING` | 2883 | `63263614cdd29f2f93cba85e992f041b31f9fc7b4033692f31269489a8a1b177` |
| `notices/msys2/gcc/COPYING` | 18002 | `231f7edcc7352d7734a96eef0b8030f77982678c516876fcb81e25b32d68564c` |
| `notices/msys2/gcc/COPYING.LIB` | 26527 | `a9bdde5616ecdd1e980b44f360600ee8783b1f99b8cc83a2beb163a0a390e861` |
| `notices/msys2/gcc/COPYING.RUNTIME` | 3324 | `9d6b43ce4d8de0c878bf16b54d8e7a10d9bd42b75178153e3af6a815bdc90f74` |
| `notices/msys2/gcc/COPYING3` | 35147 | `8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903` |
| `notices/msys2/gcc/COPYING3.LIB` | 7639 | `a853c2ffec17057872340eee242ae4d96cbf2b520ae27d903e1b2fef1a5f9d1c` |
| `notices/msys2/winpthreads/COPYING` | 2326 | `99a69660981156c21336fdb5661f89341b013c94e4bf9e1c7467b4745718397f` |
| `notices/msys2/winpthreads/COPYING.MinGW-w64-runtime/COPYING.MinGW-w64-runtime.txt` | 12155 | `1db8da07b436c68833c0673ffee3d9fcb2526047f3820b81661865dfedc79a1f` |
| `notices/msys2/winpthreads/COPYING.MinGW-w64/COPYING.MinGW-w64.txt` | 5905 | `f38e6194bd3bfa1b654f118e5acefe0aead437bbe669eee43957ccc65a7127f1` |
| `notices/msys2/winpthreads/mingw-w64-libraries/winpthreads/COPYING` | 2883 | `63263614cdd29f2f93cba85e992f041b31f9fc7b4033692f31269489a8a1b177` |
| `notices/opus-1.6.1/COPYING` | 1945 | `01e1167d54a096d123cf6dfbbeb19587278845c6481d2d66d545669846079551` |
| `recipes/managed-both-platforms-recipe.tar` | 1044480 | `eb77782a90926d109dcf95043885b909b8d47038ae146e1e1117bc1d3aa348e8` |
| `recipes/trusted-https-both-platforms-recipe.tar` | 1054720 | `58ee48c01f2c617686c1a45dd8ec895a6396a49f0c2de1d5615e60e43841bae7` |

## Linked runtime license review — partial, 12 December 2026

Re-read the actual linker evidence in run 48958802883 (not a new build).
Both binaries selected eight libgcc members: _chkstk_ms.o, _ctors.o,
_divdi3.o, _divmoddi4.o, _moddi3.o, _popcountsi2.o, _udivdi3.o, cpuinfo.o,
plus crtbegin.o and crtend.o. Also crt2.o, default-manifest.o, 12 libmingw32
members, 40 libmingwex members, nine libucrt_extra members in libmsvcrt.a,
nine libwinpthread members and generated import-library members.
GCC Runtime Library Exception 3.1 applies only where the source states it
and its conditions are met (https://www.gnu.org/licenses/gcc-exception-3.1-faq.html).
Keep GPLv3 text and exception; exact GCC member-to-source mapping and
headers are still open. No blanket exception assumed.

Read upstream MinGW source and notices at exact signed-package commit:
https://github.com/mingw-w64/mingw-w64/tree/38da246f8b5ba7bf4a8c7f01fca63febd2de53a1

- `COPYING.MinGW-w64-runtime/COPYING.MinGW-w64-runtime.txt` (blob
  776d5f1034240f6dae0ce59d592f9c6f4ad29e7d) includes overall terms, getopt,
  gdtoa/Lucent/David M. Gay, math/Sun and uncertain Cephes wording, musl
  (Rich Felker et al.) and LGPL Wine header/IDL notices. This is not a
  single ZPL-only package. The selected gdtoa.o maps to gdtoa/gdtoa.c
  (blob 1cfe1953e4c16b19dfd7a0446da5d20ec67f3de4); its license header
  requires preservation of the Lucent attribution and supporting notices.
  Review every selected math/CRT/SSP/stdio source and relevant headers;
  determine whether the uncertain Cephes terms actually affect compiled
  code rather than declaring the whole package cleared.
- `mingw-w64-crt/Makefile.am` (blob 6640a0ac8f56d8e75cdb089e915e18a3adaf872b)
  maps the selected gdtoa, math/x86, SSP and stdio objects to source.
  `crt/crtexe.c` (fd8dc5954b65dc5eeb02b11c48a9fe5681f4f420) and
  `crt/pseudo-reloc.c` (dd2a28e8c2a82fbd0d00731c38e666c09738d1f3)
  contain public-domain declarations. Include upstream DISCLAIMER.PD
  (91fb0d6dc9d1f65394cbec575a857e635868ed74); it was not separately
  collected in the notice candidate. Exact startup and header mapping
  remains to be finished.
- All nine selected winpthreads C source headers were read at this commit:
  affinity (7beca8af029223e91ddfdece08f2f3a95398e2eb),
  cond (bb78b219f11a929f423fe1b780decd0054c9008d),
  misc (46a2016fbc5423c74502f4d3aa6e7d379217389a),
  mutex (6f35170e52e111d8bf3aa53161d8fa1c709bdd27),
  rwlock (f2559c9e3c2805ede1a48afd49be635a42250f82),
  sched (9d0bef38fe2e28f54ba20b70278ae6d59d9bc8be),
  spinlock (592e583bb8be87a4ef9e9e975df17d3246496002),
  thread (07a33119c33e6fd70039da861a4d91038248d787),
  time (e091ea069141aa056c2d82707f57abed9d12591e).
  All have MIT-form headers; preserve exact years and holders (including
  Intel in mutex.c). Keep full winpthreads COPYING, including Lockless BSD
  terms, and check included headers/derived code. cond.c references ACE;
  investigate provenance before clearance. Not a complete license opinion.

## Distribution gate — proposed same-release source pairing

Use the already approved GitHub Releases channel, not expiring Actions
artifacts, mutable upstream-only links or a new server. GitHub documents
a per-asset limit below 2 GiB and no total release/bandwidth cap:
https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases
The diagnostic 266.5 MB source ZIP fits. GPLv3 section 6(d) requires
equivalent corresponding-source access alongside the object code without
additional charge: https://opensource.org/license/gpl-3.0
For a future owner-authorized release, retain the exact final Windows and
macOS FFmpeg ZIPs and complete corresponding source(s) together, with
SHA256, actual build commit, toolchain package versions and hashes,
patches, build/install instructions and per-file notices. Collect final
link maps and config from the very same build that produces retained
binaries. No claim of bit-identical rebuilds. Put license and source
directions in the binary package and release notes; retain matching
sources for as long as binary access is offered. Verify public access
and hash before production pin changes. No release or upload authorized now.
Do not install source archives on users' machines. Separate application
source and notices also need completion.

MSVC: Microsoft Learn confirms x64 v14 runtime compatibility with
2017–2026 tools and Windows 10/11, and requires a version at least as
recent as the compiler used. The actual minimum remains unproven.
https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/
https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
The official end-user license page still exposes an embedded document,
not readable full terms. Do not retry the already failed DOCX route:
https://visualstudio.microsoft.com/license-terms/vs2026-ga-visualcpp-v14-redist-runtime/
Keep central vendor provisioning, no private DLLs, no bundled redistributable,
no silent consent or execution. Clean-host provisioning with owner approval
and exact minimum OS/runtime are separate open gates.

Next: finish selected MinGW/GCC member source headers, manifest generator
terms and codec notices, resolve Cephes/ACE applicability, then complete
application native and Deno attribution/security review. No exploratory
native build or repeated source/signature run is needed merely to record
this result. A final same-artifact native/frozen validation is mandatory
only when actual distribution assets can be retained and paired.

## Selected member source follow-up

At the exact MinGW commit above, reviewed the primary source candidates
for the selected CRT, libmingw32, libmingwex and libucrt_extra objects.
Source mapping comes from mingw-w64-crt/Makefile.am and the existing link
maps, not a new binary build. Explicit public-domain declarations cover
the selected math candidates (math/x86/ldexp.c, math/ldexpf.c,
math/x86/scalbn.S, math/sincos.c, math/sincosf.c), SSP files and nine UCRT
compatibility sources. No Cephes provenance was apparent in those five
math source files; included headers and generated code still require
review. The two strtof source candidates were both examined.
The gdtoa family carries Lucent/David M. Gay notices. mingw_pformat.c
includes Keith Marshall and Lucent terms; mingw_sformat.c is ZPL, and
printf wrappers contain Keith Marshall terms. Four candidates have no
specific license header: crt/cinitexe.c, misc/mkstemp.c,
stdio/mingw_sscanf.c, stdio/mingw_vsscanf.c. General COPYING declares ZPL
unless otherwise marked; retain it and resolve provenance rather than
inventing file-level declarations. Include exact DISCLAIMER.PD and
individual attribution text in the eventual notice inventory.

GCC upstream tag releases/gcc-16.2.0 in gcc-mirror/gcc gives these primary
source candidates for all eight selected archive members and two startup
objects (Git blob SHA-1, not archive SHA256):

| Source | Blob | Member mapping |
| --- | --- | --- |
| libgcc/libgcc2.c | 2d4434c6fd5ad92878fe8de550fc6ff2d4a11d1c | _ctors, _divdi3, _divmoddi4, _moddi3, _popcountsi2, _udivdi3 |
| libgcc/config/i386/cygwin.S | d96578bdc45de270be6c894802a68fd7a5127721 | _chkstk_ms |
| libgcc/config/i386/cpuinfo.c | 1af0cfb3eefe265b9d6df30c4d909779b72936f6 | cpuinfo |
| libgcc/config/i386/cygming-crtbegin.c | 8435a125817fc6e174cde70bc7d99d373e0c6e93 | crtbegin |
| libgcc/config/i386/cygming-crtend.c | 3dfae1eb7e425f45327907d8035e8f43d006eafb | crtend |

All five upstream primary files explicitly declare GPL-3.0-or-later
with GCC Runtime Library Exception 3.1. libgcc/config/i386/t-cygming
and libgcc/Makefile.in corroborate the startup and libgcc2 build rules.
Still require exact byte comparison against the signed nested source
archive, inspection of distributor patch targets and relevant headers.
The manifest generator itself must be read, not executed. No general
license clearance or new native build follows from this review.

## Exact GCC and manifest terms — targeted verification PASS

[Run 48965817930](https://github.com/Giumag/spot-desk/actions/runs/48965817930),
job 150605240624, commit d5c4ca9be19f62fc06aea5466256e7583fceeac2:
five reviewed upstream Git blobs matched byte-for-byte in the exact signed
MSYS2 nested GCC archive, including explicit GCC Runtime Library Exception
3.1 text. Source SHA256 values:

| Source | SHA256 |
| --- | --- |
| libgcc/config/i386/cygwin.S | `dcfa7bf32b80b874c74db182e57f79e3e2bb29fb0ac0e080ae6063ea910c7123` |
| libgcc/config/i386/cygming-crtend.c | `3f94421847d09ef9bb3ea0836dfd542b7e74c65b53f75c8238a1b650a7a510b5` |
| libgcc/config/i386/cygming-crtbegin.c | `1cc4372b67a2bf0990f84d36e7878fcb7e5cfcf21f111277ba7bc07383caa1f0` |
| libgcc/config/i386/cpuinfo.c | `6be9a1064607e3582556691ae7e31eeb5ace02f04eade2dead51b622c067d8dc` |
| libgcc/libgcc2.c | `83e1247be3f78dd8c70d32c4df95f04161c0f47838cf62be8cdb5b9eb2f06c34` |

All 16 distributor patch files were enumerated with hashes and target paths.
None directly modifies these five primary files; compiler configuration
and generated/header effects are not excluded. Preserve the signed source
package and patches. The exact manifest generator genrc.py (SHA256
f2bfbcd92ab28d8671dda5a1485aae150ce5d5faf4395a6a4462cacd2a6fb60a) was read,
not executed. It emits a standard XML application manifest and RC wrapper.
The signed PKGBUILD declares public domain, but genrc.py itself has no
explicit license header; do not claim independent author dedication.
The initial run 48965799373 failed on module import, fixed by using
python -m tools.check_ffmpeg_runtime_terms. No native build or artifact.

## Notice delivery design and codec review

FFmpeg n9.1 LICENSE.md explicitly documents GPLv3 with the configured flags,
and the IJG attribution/modification notice for libjpeg-derived source files.
Keep the IJG notice conservatively (even if a specific object is not in an
observed map); confirm exact final linked files and changes. Xiph Ogg 1.3.6,
Vorbis 1.3.7 and Opus 1.6.1 upstream COPYING files use BSD-style terms; keep
their full texts, attribution and Opus patent-license references. LAME 4.1
exact archive LICENSE and COPYING must be read, not inferred from older tags.

The current diagnostic check_ffmpeg_managed.py produces only two binary
members. The production dependency_install.py verifies ZIP safety and
extracts only pinned executable members; it deletes the downloaded ZIP.
Generation validation intentionally rejects unexpected entries. Merely
adding notices to the managed ZIP would not retain them on the user's
machine. Plan: include a complete FFmpeg notice set and corresponding
source directions both in eventual standalone binary ZIPs and in the
application's own distributed notice materials, visible after installation.
No change to the secure managed generation contract just for license text.
Use exact final artifact source links and hashes, not the temporary CI ZIP.
The source archive must remain accessible with the binary release.

Deno 2.9.9 exact upstream commit 2dd4b99cebf52880ce1a8549fb4bdb2b5850335f:
Cargo.lock blob c5134ae211e89d661acd3d2f5fa107259a4e88b0 has 1128
package records, not an actual linked SBOM. It includes v8 158.0.0
(deno_v8 0.6.0), ring 0.17.14, rustls 0.23.48, aws-lc-sys 0.40.0
and 0.47.0, libsqlite3-sys 0.38.2, libz-sys 1.1.20, openssl-sys 0.9.118,
libffi-sys 4.2.2, brotli 9.1.3, zstd-sys 2.2.0+zstd.1.6.0. These are
candidate transitive dependencies only. Continue direct vendor download
with consent, not SpotDesk redistribution or mirroring. Keep MIT notice
and official release/source directions; review actual upstream binary
third-party notices and advisories separately. Do not equate lockfile
presence with incorporation or infer a GPL obligation for separate MIT
vendor software merely from its use as a child process.

## Extended source notice collection — verified 12 December 2026

[Run 48967770592](https://github.com/Giumag/spot-desk/actions/runs/48967770592),
job 150611376182, commit 40994d2b22df7d9be2c2b010380aaacbb4bfd006,
PASS. The source-only candidate ZIP round-trip verified every member
against its manifest: 80 entries plus manifest.json, 63 notice entries
(including acknowledgement), 40 additional notice entries. ZIP
266571823 bytes SHA256
3ded71418375d8abc66b7aa81144d8444139e8750e552ef82f3216a7b055ffdb.
The diagnostic ZIP is temporary, not retained or published. No new native
build, pin change, or release.

Prior run 48967330540 verified the five codec archives, signed MSYS2
payloads and the first 19 additional notices, then failed on a ZPL
disclaimer check expecting singular warranty. The correction accepts
the reviewed singular/plural wording; the upstream source identity
checks are unchanged. The earlier transport failure 48967241892 did
not recur. These are candidate notices, not an assertion of complete
license review.

The exact LAME 4.1 archive LICENSE (503 bytes,
5c1f8d44f1eacbea3e1c31ff6ee11a4e1690ccbed4ee4af16de3b6eb61dc69a8)
was read in the successful log. It identifies LGPL terms in COPYING,
requires acknowledgement and upstream website reference, and calls for
release of modifications under LGPL. The actual recipe links libmp3lame.a;
retain full COPYING (25281 bytes,
e64f9c5a18f56828c10a575df13ade641aa3af4512a7afe6c411256943b57aaf),
source and exact recipe. No LAME source patch in the reviewed recipe.
The LAME notice should be explicit in distributed materials:
https://lame.sourceforge.io/ . Preserve complete terms and comply with
applicable LGPL/GPL conditions for the static combined FFmpeg program.

The historical ACE+TAO+CIAO 5.8.2 tag resolves to
cb4d1c55d4c536284e9f05daedb9fb8b384244dd (2010-09-04, before the
2010-09-22 date in winpthreads cond.c). ACE/COPYING blob
27a543f495f6661131c4e3c87cda2b7d5722e2bf is preserved verbatim in
docs/licenses/ACE-5.8.2-reference.txt, as a conservative reference.
It permits source/object redistribution and modified versions, with
copyright, non-misappropriation and naming conditions. Exact derivation
of cond.c from a particular ACE revision is not established by this
date or by the comparison with ACE/ace/OS_NS_Thread.cpp. Do not label
ACE 5.8.2 as an independently linked library. Keep the explicit MinGW
header and the ACE reference; resolve applicability and provenance.
Public historical reference: https://www.dre.vanderbilt.edu/~schmidt/TAO-copying.html .

Deno upstream LICENSE.md exact blob b641c75c0b04ccfddcb1145d2554ab49b6ca9411
is preserved verbatim in docs/licenses/Deno-2.9.9-MIT.txt. This covers
the parent MIT notice, not all V8/native/Rust components.

The previous application source-availability artifact 16420173475 was
reopened on 12 December; ZIP hash matched
b292833df388bcfa87681583a4f14dbf933fa738c0c4154985c59f7ce51791c0.
The manifest still contains all 70 verified archive records
(286369300 bytes downloaded in the original run), and the native
notice candidates. It expires on 17 December: use it as review evidence,
not a public source distribution or proof of native correspondence.
No repeat of its source-download workflow is needed for review.

MSVC remains a separate external prerequisite: Microsoft's documentation
restricts redistribution of the redistributable installer and individual
binaries to licensed Visual Studio users subject to its terms. Do not
bundle either. The existing per-user installer blocks if central runtime
verification fails and offers the official Microsoft page interactively.
Keep this path unless a consent-based vendor provisioning change is
separately approved and tested. No silent installation or UAC exercise.
https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files

Next release preparation: exact final application notice payload (wheel
and native files, actual build), source package with scripts and matching
source materials; final retained FFmpeg source/binary pairing, verification
of actual source access, and clean-host acceptance. Do not rerun
48967770592 merely to repeat the extended notice inventory.
