"""Build a source-pinned, native FFmpeg with bounded HLS and system TLS capability candidate in CI.

No release, binary upload, provider trial or managed dependency change.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request

# FFmpeg: homebrew-ffmpeg formula (9.1); LAME: Fossies archive digest (4.1).
# Xiph: publisher SHA256 on xiph.org/downloads and opus-codec.org/downloads.
SOURCES = (
    ("libogg-1.3.6", "https://downloads.xiph.org/releases/ogg/libogg-1.3.6.tar.xz",
     "5c8253428e181840cd20d41f3ca16557a9cc04bad4a3d04cce84808677fa1061"),
    ("libvorbis-1.3.7", "https://downloads.xiph.org/releases/vorbis/libvorbis-1.3.7.tar.xz",
     "b33cc4934322bcbf6efcbacf49e3ca01aadbea4114ec9589d1b1e9d20f72954b"),
    ("opus-1.6.1", "https://downloads.xiph.org/releases/opus/opus-1.6.1.tar.gz",
     "6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1"),
    ("lame-4.1", "https://downloads.sourceforge.net/project/lame/lame/4.1/lame-4.1.tar.gz",
     "9e429838b6f7d222c1c8b13aba22adf51a3dbb5e85ef835a1a9dc3d17967bb11"),
    ("ffmpeg-9.1", "https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz",
     "1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433"),
)


def approved(url):
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    if (u.scheme != "https" or u.username or u.password or u.port not in (None, 443)
            or not (host in {"ffmpeg.org", "www.ffmpeg.org", "downloads.xiph.org",
                             "ftp.osuosl.org", "sourceforge.net"}
                    or host.endswith(".sourceforge.net"))):
        raise RuntimeError(f"Unreviewed source origin: {url}")


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        approved(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_source(root, name, url, expected):
    approved(url)
    archive = root / (name + ".archive")
    opener = urllib.request.build_opener(Redirects())
    req = urllib.request.Request(url, headers={"User-Agent": "SpotDesk-source-candidate/1.0"})
    sha = hashlib.sha256()
    size = 0
    with opener.open(req, timeout=60) as response, archive.open("xb") as file:
        approved(response.geturl())
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > 64 * 1024 * 1024:
                raise RuntimeError("Source archive exceeds bound")
            sha.update(chunk)
            file.write(chunk)
    if sha.hexdigest() != expected:
        raise RuntimeError(f"Source digest mismatch: {name}")
    print("Verified source:", name, size, expected, flush=True)
    with tarfile.open(archive, "r:*") as tar:
        members = tar.getmembers()
        if len(members) > 40000 or sum(m.size for m in members) > 512 * 1024 * 1024:
            raise RuntimeError("Unexpected source archive size")
        if any(Path(m.name).parts[:1] != (name,) for m in members):
            raise RuntimeError("Unexpected source archive root")
        tar.extractall(root, members=members, filter="data")
    return root / name


def run(args, cwd, env, timeout=900):
    print("RUN", args, flush=True)
    subprocess.run(args, cwd=cwd, env=env, check=True, timeout=timeout)


def capture(args, env):
    return subprocess.check_output(args, env=env, text=True, timeout=30,
                                   stderr=subprocess.STDOUT)


async def check_input_containers(ffmpeg, env, root):
    """Use upstream conversion with synthetic provider-like local inputs."""
    from tools.check_conversion import create_tone
    from spotdl.utils.ffmpeg import async_convert, _build_ffmpeg_arguments

    folder = root / "container-fixtures"
    folder.mkdir()
    tone = folder / "tone.wav"
    create_tone(tone)
    binary = str(executable(ffmpeg, "ffmpeg"))
    probe = str(executable(ffmpeg, "ffprobe"))
    for suffix, codec, encoder, output_format in (
            ("webm", "opus", "libopus", "opus"),
            ("m4a", "aac", "aac", "m4a")):
        source = folder / ("input." + suffix)
        run([binary, "-v", "error", "-i", str(tone), "-c:a", encoder,
             "-b:a", "128k", str(source)], folder, env, timeout=30)
        for fmt, expected, bitrate in ((output_format, codec, None),
                                        (output_format, codec, "96k"),
                                        ("mp3", "mp3", "128k")):
            output = folder / f"{suffix}-{bitrate or 'copy'}.{fmt}"
            arguments = _build_ffmpeg_arguments(source, output, fmt, bitrate)
            copy_requested = "-c:a" in arguments and arguments[arguments.index("-c:a") + 1] == "copy"
            if copy_requested != (bitrate is None):
                raise RuntimeError(f"Unexpected upstream copy mode: {arguments}")
            progress = []
            ok, error = await asyncio.wait_for(
                async_convert(source, output, ffmpeg=binary, output_format=fmt,
                              bitrate=bitrate, progress_handler=progress.append), timeout=60)
            if not ok or not progress or progress[0] != 0 or progress[-1] != 100:
                raise RuntimeError(f"Input conversion failed: {error}, {progress}")
            info = json.loads(capture([probe, "-v", "error", "-select_streams", "a:0",
                                       "-show_entries", "stream=codec_name,channels:format=duration",
                                       "-of", "json", str(output)], env))
            stream = info["streams"][0]
            if (stream["codec_name"] != expected or stream["channels"] != 2
                    or not 3.8 <= float(info["format"]["duration"]) <= 4.2):
                raise RuntimeError(f"Unexpected container result: {info}")
            run([binary, "-v", "error", "-xerror", "-i", str(output),
                 "-map", "0:a:0", "-f", "null", "-"], folder, env, timeout=30)
            if copy_requested:
                def packets(path):
                    data = json.loads(capture([
                        probe, "-v", "error", "-select_streams", "a:0", "-show_packets",
                        "-show_entries", "packet=data_hash", "-show_data_hash", "sha256",
                        "-of", "json", str(path)], env))
                    return [packet["data_hash"] for packet in data["packets"]]

                original = packets(source)
                if not original or original != packets(output):
                    raise RuntimeError("Stream copy changed encoded audio packets")
            print(f"PASS input {suffix}/{codec} -> {fmt}/{bitrate or 'copy'}", flush=True)


def check_loopback(root, ffmpeg, env):
    """Reuse the pinned Deno diagnostic and guarded upstream HTTP fixture."""
    path_file = root / "deno-path"
    path_file.touch(exist_ok=False)
    deno_env = dict(env, RUNNER_TEMP=str(root), GITHUB_PATH=str(path_file))
    run([sys.executable, "-m", "tools.check_deno_candidate"], Path.cwd(), deno_env, timeout=300)
    paths = path_file.read_text(encoding="utf-8").splitlines()
    if len(paths) != 1:
        raise RuntimeError("Unexpected validated Deno path")
    directory = Path(paths[0]).resolve(strict=True)
    deno = executable(directory, "deno")
    if directory.parent != root or not deno.is_file():
        raise RuntimeError("Unexpected Deno fixture directory")
    fixture_env = dict(env, PATH=os.pathsep.join((str(ffmpeg), str(directory), env["PATH"])),
                       DENO_DIR=str(root / "deno-cache"), DENO_DISABLE_NODE_SHIM="1")
    if Path(shutil.which("deno", path=fixture_env["PATH"])).resolve() != deno:
        raise RuntimeError("Unexpected Deno on private PATH")
    run([sys.executable, "-m", "tools.check_download"], Path.cwd(), fixture_env, timeout=1000)


def executable(directory, name):
    return directory / (name + (".exe" if os.name == "nt" else ""))


def check_pe_imports(path):
    from tools.check_deno_candidate import check_architecture
    import pefile

    check_architecture(path, "win32")
    system = Path(os.environ["SystemRoot"]) / "System32"
    allowed = {
        "kernel32.dll", "kernelbase.dll", "ntdll.dll", "ucrtbase.dll",
        "msvcrt.dll", "advapi32.dll", "bcrypt.dll", "crypt32.dll",
        "user32.dll", "gdi32.dll", "shell32.dll", "ole32.dll",
        "oleaut32.dll", "uuid.dll", "ws2_32.dll", "winmm.dll",
        "version.dll", "psapi.dll", "secur32.dll", "shlwapi.dll", "ncrypt.dll",
        "iphlpapi.dll",
    }
    pe = pefile.PE(str(path), fast_load=True)
    try:
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
        imports = sorted({entry.dll.decode("ascii").lower()
                          for table in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
                          for entry in getattr(pe, table, [])})
        if not imports:
            raise RuntimeError("Missing PE import table")
        print("PE imports:", path.name, imports, flush=True)
        for lib in imports:
            if lib.startswith(("api-ms-win-crt-", "api-ms-win-core-")) and lib.endswith(".dll"):
                continue
            if lib not in allowed or not (system / lib).is_file():
                raise RuntimeError(f"Unreviewed native import: {lib}")
        print("PE subsystem/minimum header:", pe.OPTIONAL_HEADER.Subsystem,
              pe.OPTIONAL_HEADER.MajorSubsystemVersion, pe.OPTIONAL_HEADER.MinorSubsystemVersion,
              flush=True)
    finally:
        pe.close()


REVIEWED_WINDOWS_LINK_OWNERS = {
    "mingw-w64-ucrt-x86_64-crt 14.0.0.r777.g38da246f8-2",
    "mingw-w64-ucrt-x86_64-windows-default-manifest 20260815-1",
    "mingw-w64-ucrt-x86_64-gcc 16.2.0-7",
    "mingw-w64-ucrt-x86_64-winpthreads 14.0.0.r777.g38da246f8-2",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-output", type=Path,
                        help="Retain the checked native binary pair privately in a new directory")
    cli = parser.parse_args()
    target = (platform.system(), platform.machine().lower())
    windows = target == ("Windows", "amd64")
    ci = os.environ.get("GITHUB_ACTIONS") == "true"
    owner = cli.owner_output is not None
    if (target not in {("Darwin", "arm64"), ("Windows", "amd64")}
            or owner == ci):
        raise RuntimeError("Native CI or explicit owner-local build required")
    if owner:
        if sys.version_info[:2] != (3, 13):
            raise RuntimeError("Use the native locked CPython 3.13 environment")
        repo = Path(__file__).resolve().parents[1]
        if Path.cwd().resolve() != repo:
            raise RuntimeError("Run from the repository root")
        owner_output = cli.owner_output.absolute()
        if os.path.lexists(owner_output) or not owner_output.parent.is_dir():
            raise RuntimeError("Owner output must be a new directory with an existing parent")
        commit = capture(["git", "rev-parse", "HEAD"], os.environ).strip()
        if not re.fullmatch(r"[a-f0-9]{40}", commit) or capture(
                ["git", "status", "--porcelain", "--untracked-files=no"], os.environ).strip():
            raise RuntimeError("Owner build requires an exact clean tracked checkout")
    if windows:
        msys_path = os.environ.get("SPOTDESK_MSYS2_ROOT")
        if not msys_path:
            raise RuntimeError("Set SPOTDESK_MSYS2_ROOT to the prepared native UCRT64 toolchain")
        msys = Path(msys_path).resolve(strict=True)
        bash = msys / "usr/bin/bash.exe"
        compiler = msys / "ucrt64/bin/gcc.exe"
        pkg_config = "pkg-config"
        if not all(p.is_file() for p in (bash, compiler, msys / "ucrt64/bin/pkg-config.exe")):
            raise RuntimeError("Missing reviewed MSYS2 UCRT64 toolchain")
        system = Path(os.environ["SystemRoot"])
        runtime_path = os.pathsep.join(map(str, (system / "System32", system)))
    else:
        pkg_config = shutil.which("pkg-config")
        if not pkg_config:
            raise RuntimeError("Runner build-only pkg-config is missing")
        runtime_path = "/usr/bin:/bin:/usr/sbin:/sbin"
        toolchain = capture(["/usr/bin/clang", "--version"], os.environ)
        print("Toolchain:", toolchain, flush=True)
    with tempfile.TemporaryDirectory(prefix="spotdesk-ffmpeg-source-",
                                     dir=os.environ["RUNNER_TEMP"] if ci else None) as folder:
        root = Path(folder).resolve()
        sources = {name: fetch_source(root, name, url, sha) for name, url, sha in SOURCES}
        prefix = root / "prefix"
        prefix.mkdir()
        # No Homebrew codec libraries, no inherited compiler/linker flags.
        env = {k: v for k, v in os.environ.items()
               if k not in {"CFLAGS", "CPPFLAGS", "CXXFLAGS", "LDFLAGS", "LIBRARY_PATH",
                            "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "PKG_CONFIG_PATH",
                            "SDKROOT", "MACOSX_DEPLOYMENT_TARGET", "DYLD_LIBRARY_PATH",
                            "DYLD_FALLBACK_LIBRARY_PATH", "ACLOCAL_PATH", "CONFIG_SITE",
                            "CC", "CXX", "AR", "RANLIB"}}
        env.update(PATH="/usr/bin:/bin:/usr/sbin:/sbin",
                   CC="/usr/bin/clang", CXX="/usr/bin/clang++",
                   PKG_CONFIG=pkg_config, PKG_CONFIG_LIBDIR=str(prefix / "lib/pkgconfig"),
                   CFLAGS="-O2 -mmacosx-version-min=13.0",
                   CPPFLAGS="-I" + str(prefix / "include"),
                   LDFLAGS="-L" + str(prefix / "lib") + " -mmacosx-version-min=13.0",
                   MACOSX_DEPLOYMENT_TARGET="13.0")
        if windows:
            if any(c.isspace() for c in str(prefix)):
                raise RuntimeError("Source build requires a space-free temporary prefix")
            env.pop("MACOSX_DEPLOYMENT_TARGET", None)
            env.update(PATH=os.pathsep.join(map(str, (msys / "ucrt64/bin",
                                                      msys / "usr/bin", runtime_path))),
                       MSYSTEM="UCRT64", CHERE_INVOKING="1",
                       CC="gcc", CXX="g++", PKG_CONFIG="pkg-config",
                       PKG_CONFIG_LIBDIR=(prefix / "lib/pkgconfig").as_posix(),
                       CFLAGS="-O2 -D_WIN32_WINNT=0x0A00",
                       CPPFLAGS="-I" + (prefix / "include").as_posix(),
                       LDFLAGS="-L" + (prefix / "lib").as_posix() + " -static -static-libgcc -static-libstdc++")
            toolchain = capture([str(compiler), "--version"], env)
            print("Toolchain:", toolchain, flush=True)
            print("Target:", capture([str(compiler), "-dumpmachine"], env), flush=True)
            packages = capture([str(msys / "usr/bin/pacman.exe"), "-Q"], env)
            print("Toolchain package inventory:", packages, flush=True)
            if owner and not REVIEWED_WINDOWS_LINK_OWNERS <= set(packages.splitlines()):
                raise RuntimeError("UCRT64 linked package versions differ from the retained source set")
            for utility in ("cmp", "diff"):
                if not (msys / "usr/bin" / (utility + ".exe")).is_file():
                    raise RuntimeError(f"Missing required build utility: {utility}")

        def build_run(args, cwd, timeout=900):
            if windows:
                args = [str(bash), "--noprofile", "--norc", "-c", 'exec "$@"', "bash", *args]
            run(args, cwd, env, timeout=timeout)

        prefix_arg = prefix.as_posix()
        jobs = str(min(os.cpu_count() or 2, 4))
        for name, *_ in SOURCES[:-1]:
            source = sources[name]
            if not windows and name == "libvorbis-1.3.7":
                # PowerPC-era flag rejected by modern Apple ARM64 linker.
                # Preserve this exact build-only patch with corresponding source.
                # https://mail-index.netbsd.org/pkgsrc-changes/2023/08/04/msg280080.html
                configure = source / "configure"
                data = configure.read_bytes()
                # Match the Darwin CFLAGS assignment documented in pkgsrc,
                # not every occurrence in the generated libtool configure.
                flag = b" -force_cpusubtype_ALL"
                context = b'CFLAGS="-DDARWIN -fno-common -force_cpusubtype_ALL -Wall -g -O3 -ffast-math -fsigned-char"'
                count = data.count(context)
                print("Vorbis configure flag/context counts:", data.count(flag), count, flush=True)
                if count != 1:
                    raise RuntimeError("Unexpected Vorbis Darwin CFLAGS context")
                patched = data.replace(context, context.replace(flag, b""), 1)
                configure.write_bytes(patched)
                print("Vorbis configure patch SHA256:", hashlib.sha256(data).hexdigest(),
                      "->", hashlib.sha256(patched).hexdigest(), flush=True)
            args = ["./configure", "--prefix=" + prefix_arg, "--disable-shared", "--enable-static"]
            if name.startswith("lame-"):
                args += ["--disable-frontend", "--disable-decoder", "--disable-gtktest"]
            if name.startswith("opus-"):
                args += ["--disable-extra-programs", "--disable-doc"]
            build_run(args, source)
            build_run(["make", "-j" + jobs], source)
            build_run(["make", "install"], source)
        ffmpeg = sources["ffmpeg-9.1"]
        # Explicit minimal media scope. Enable a small set of native codecs
        # and containers for typical local audio and the existing JPEG fixture.
        args = [
            "./configure", "--prefix=" + prefix_arg, "--cc=" + env["CC"],
            "--pkg-config=" + pkg_config, "--pkg-config-flags=--static",
            "--extra-cflags=" + env["CPPFLAGS"] + " " + env["CFLAGS"],
            "--extra-ldflags=" + env["LDFLAGS"],
            "--disable-autodetect", "--enable-network", "--disable-shared",
            "--enable-static", "--disable-everything", "--disable-doc",
            "--disable-debug", "--disable-ffplay", "--disable-avdevice",
            "--enable-gpl", "--enable-version3",
            "--enable-libmp3lame", "--enable-libvorbis", "--enable-libopus",
            "--enable-protocol=file,pipe,http,https,tcp,tls,httpproxy,crypto",
            "--enable-demuxer=aac,ac3,aiff,asf,flac,matroska,mov,mp3,ogg,wav,image2,hls,mpegts",
            "--enable-muxer=adts,flac,ipod,mp4,mp3,ogg,opus,wav,webm,matroska,null,image2,mpegts",
            "--enable-bsf=aac_adtstoasc",
            "--enable-decoder=aac,aac_latm,ac3,alac,flac,mp3,mp3float,opus,vorbis,wmav1,wmav2,pcm_s16le,pcm_s16be,pcm_s24le,pcm_s24be,pcm_s32le,pcm_f32le,pcm_f64le,pcm_u8,mjpeg,png,wrapped_avframe",
            "--enable-encoder=aac,flac,libmp3lame,libvorbis,libopus,pcm_s16le,mjpeg",
            "--enable-parser=aac,aac_latm,ac3,flac,mpegaudio,opus,vorbis,mjpeg,png",
            "--enable-filter=aformat,aresample,anull,atrim,asetpts,format,scale,null,trim,setpts,color",
            # Existing synthetic cover generation uses a local lavfi input.
            "--enable-avdevice", "--enable-indev=lavfi",
        ]
        if windows:
            args += ["--target-os=mingw32", "--arch=x86_64", "--enable-schannel",
                     "--disable-protocol=dtls,udp"]
            # FFmpeg 9.1's SChannel capability check unconditionally enables
            # DTLS (and thus UDP) when the SDK exposes SECPKG_ATTR_DTLS_MTU.
            # Honor explicit component selection; keep ordinary TLS intact.
            # Preserve this exact build-only patch with corresponding source.
            configure = ffmpeg / "configure"
            data = configure.read_bytes()
            context = (b'enabled schannel && check_cc dtls_protocol "windows.h security.h schnlsp.h" '
                       b'"int i = SECPKG_ATTR_DTLS_MTU;" -DSECURITY_WIN32')
            if data.count(context) != 1:
                raise RuntimeError("Unexpected FFmpeg SChannel DTLS configure context")
            patched = data.replace(context, b"enabled dtls_protocol && " + context, 1)
            configure.write_bytes(patched)
            print("FFmpeg configure patch SHA256:", hashlib.sha256(data).hexdigest(),
                  "->", hashlib.sha256(patched).hexdigest(), flush=True)
            # SChannel also references UDP helpers inside tls_handshake.
            # Compile the datagram-only block only when DTLS is configured,
            # as already done for other DTLS-only code in the same file.
            schannel = ffmpeg / "libavformat/tls_schannel.c"
            data = schannel.read_bytes()
            context = (
                b"            if (s->is_dtls && !recv_addr_len) {\n"
                b"                ff_udp_get_last_recv_addr(uc, &recv_addr, &recv_addr_len);\n"
                b"\n"
                b"                if (s->listen) {\n"
                b"                    ret = ff_udp_set_remote_addr(uc, (struct sockaddr *)&recv_addr, recv_addr_len, 1);\n"
                b"                    if (ret < 0) {\n"
                b'                        av_log(h, AV_LOG_ERROR, "Failed connecting udp context\\n");\n'
                b"                        goto fail;\n"
                b"                    }\n"
                b'                    av_log(h, AV_LOG_TRACE, "Set UDP remote addr on UDP socket, now \'connected\'\\n");\n'
                b"                }\n"
                b"            }\n"
            )
            if data.count(context) != 1:
                raise RuntimeError("Unexpected SChannel UDP handshake context")
            patched = data.replace(context, b"#if CONFIG_DTLS_PROTOCOL\n" + context + b"#endif\n", 1)
            schannel.write_bytes(patched)
            print("SChannel source patch SHA256:", hashlib.sha256(data).hexdigest(),
                  "->", hashlib.sha256(patched).hexdigest(), flush=True)
            openssl = msys / "usr/bin/openssl.exe"
        else:
            args += ["--enable-securetransport"]
            openssl = Path("/usr/bin/openssl")
        # Generate a disposable, deliberately untrusted loopback TLS certificate.
        # Never change an OS trust store or turn verification off.
        cert = root / "localhost.pem"
        key = root / "localhost-key.pem"
        run([str(openssl), "req", "-x509", "-newkey", "rsa:2048", "-nodes",
             "-days", "1", "-subj", "/CN=localhost",
             "-keyout", str(key), "-out", str(cert)], root, env, timeout=30)
        build_run(args, ffmpeg)
        # Reject any unexpected protocol as soon as configure completes,
        # before investing CI time in compiling the FFmpeg executables.
        expected = {"file", "pipe", "http", "https", "tcp", "tls", "httpproxy", "crypto"}
        components = (ffmpeg / "config_components.h").read_text(encoding="utf-8")
        configured = {match.lower() for match in
                      re.findall(r"(?m)^#define CONFIG_([A-Z0-9_]+)_PROTOCOL 1\s*$", components)}
        print("Configured protocol surface:", sorted(configured), flush=True)
        if configured != expected:
            raise RuntimeError(f"Unexpected configured protocol surface: {configured}")
        targets = ["ffmpeg.exe", "ffprobe.exe"] if windows else ["ffmpeg", "ffprobe"]
        if windows:
            # Separate link maps for the actual executable links, without
            # changing configure probes, compiler flags or media capabilities.
            from tools.check_ffmpeg_link_map import check_link_maps
            makefile = ffmpeg / "spotdesk-link-map.mk"
            makefile.write_text(
                "ffmpeg_g.exe: private LDEXEFLAGS += -Wl,-Map,ffmpeg.link.map\n"
                "ffprobe_g.exe: private LDEXEFLAGS += -Wl,-Map,ffprobe.link.map\n",
                encoding="ascii")
            build_run(["make", "-f", "Makefile", "-f", makefile.name,
                       "-j" + jobs, *targets], ffmpeg, timeout=1800)
            reports = check_link_maps(ffmpeg, prefix, msys, env)
            if owner:
                owners = {item["owner"].split(" is owned by ", 1)[1]
                          for report in reports.values() for item in report["inputs"]
                          if item["group"] == "toolchain"}
                if owners != REVIEWED_WINDOWS_LINK_OWNERS:
                    raise RuntimeError(f"Unmatched linked Windows source packages: {owners}")
        else:
            build_run(["make", "-j" + jobs, *targets], ffmpeg, timeout=1800)
        if windows:
            env["PATH"] = runtime_path
            env["NoDefaultCurrentDirectoryInExePath"] = "1"
        for name in ("ffmpeg", "ffprobe"):
            path = executable(ffmpeg, name)
            if windows:
                check_pe_imports(path)
            else:
                arch = capture(["/usr/bin/lipo", "-archs", str(path)], env).strip()
                if arch != "arm64":
                    raise RuntimeError(f"Wrong native architecture: {arch}")
                links = capture(["/usr/bin/otool", "-L", str(path)], env)
                print(links, flush=True)
                for line in links.splitlines()[1:]:
                    lib = line.strip().split(" (", 1)[0]
                    if not lib.startswith(("/usr/lib/", "/System/Library/")):
                        raise RuntimeError(f"Unexpected dynamic library: {lib}")
            version = capture([str(path), "-version"], env)
            print(version, flush=True)
            if f"{name} version 9.1" not in version:
                raise RuntimeError("Unexpected candidate version")
            with path.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            print("Candidate", name, path.stat().st_size, digest, flush=True)
        for option, banned in (("-filters", ("zmq", "azmq", "drawtext", "subtitles")),
                               ("-protocols", ("dtls", "udp", "rtmp", "ftp", "srt", "concat", "subfile")),
                               ("-encoders", ("libx264", "libx265"))):
            output = capture([str(executable(ffmpeg, "ffmpeg")), "-hide_banner", option], env)
            print(output, flush=True)
            for name in banned:
                if re.search(r"\b" + name + r"\b", output):
                    raise RuntimeError(f"Unexpected enabled component: {name}")
        protocols = capture([str(executable(ffmpeg, "ffmpeg")), "-hide_banner", "-protocols"], env)
        actual = {line.strip() for line in protocols.splitlines() if line.startswith("  ")}
        if actual != expected:
            raise RuntimeError(f"Unexpected protocol surface: {actual}")
        env["PATH"] = os.pathsep.join((str(ffmpeg), runtime_path))
        env["SPOTDESK_HLS_CERT"] = str(cert)
        env["SPOTDESK_HLS_KEY"] = str(key)
        for key_name in tuple(env):
            if key_name.lower() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}:
                env.pop(key_name)
        env["NO_PROXY"] = "127.0.0.1,localhost"
        env["no_proxy"] = env["NO_PROXY"]
        if windows:
            os.environ["PATH"] = env["PATH"]
            os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
        for name in ("ffmpeg", "ffprobe"):
            if Path(shutil.which(name, path=env["PATH"])).resolve() != executable(ffmpeg, name):
                raise RuntimeError("Unexpected executable on private PATH")
        local_arg = ["--owner-local"] if owner else []
        run([sys.executable, "-m", "tools.check_ffmpeg_https", *local_arg], Path.cwd(), env, timeout=120)
        if ci and os.environ.get("SPOTDESK_HTTPS_ONLY") == "1":
            print("Targeted trusted HTTPS diagnostic; other matrices previously validated at 2ade7ab.")
            return
        run([sys.executable, "-m", "tools.check_conversion"], Path.cwd(), env, timeout=600)
        print("PASS: native source-pinned local audio candidate and existing offline conversion matrix")
        asyncio.run(check_input_containers(ffmpeg, env, root))
        run([sys.executable, "-m", "tools.check_hls_candidate", *local_arg], Path.cwd(), env, timeout=180)
        if owner:
            from tools.check_ffmpeg_managed import pack_candidate, sha
            archive, manifest_file, manifest = pack_candidate(root, ffmpeg)
            evidence = {
                "scope": "Private owner-local native FFmpeg candidate, not distribution clearance",
                "recipe_commit": commit,
                "platform": list(target),
                "python": platform.python_version(),
                "toolchain": toolchain,
                "sources": [{"name": n, "url": u, "sha256": h} for n, u, h in SOURCES],
                "windows_link_maps": reports if windows else None,
                "archive_sha256": manifest["digest"],
            }
            owner_output.mkdir()
            for item in (archive, manifest_file):
                destination = owner_output / item.name
                with item.open("rb") as source, destination.open("xb") as dest:
                    shutil.copyfileobj(source, dest)
                if sha(destination) != sha(item):
                    raise RuntimeError("Retained file changed")
            with (owner_output / "build-evidence.json").open("x", encoding="utf-8") as stream:
                json.dump(evidence, stream, indent=2, sort_keys=True)
            print("PASS: owner-local native binary pair retained:", owner_output, flush=True)
            print("No managed Deno transfer, binary upload or public distribution.", flush=True)
            return
        run([sys.executable, "-m", "tools.check_ffmpeg_managed",
             str(root), str(ffmpeg)], Path.cwd(), env, timeout=1200)
        print("PASS: native audio, HLS and managed ZIP fixture")
        print("Not a release, not complete source/license clearance, no live providers tested.")


if __name__ == "__main__":
    main()
