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
Positive trusted HTTPS and encrypted HLS are not verified. SecureTransport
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
