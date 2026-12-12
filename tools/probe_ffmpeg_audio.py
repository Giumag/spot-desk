"""Build a source-pinned, local-only ARM64 FFmpeg capability candidate in CI.

No release, binary upload, provider trial or managed dependency change.
"""
import hashlib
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


def main():
    if (platform.system(), platform.machine(), os.environ.get("GITHUB_ACTIONS")) != ("Darwin", "arm64", "true"):
        raise RuntimeError("Disposable native ARM64 CI only")
    pkg_config = shutil.which("pkg-config")
    if not pkg_config:
        raise RuntimeError("Runner build-only pkg-config is missing")
    print("Toolchain:", capture(["/usr/bin/clang", "--version"], os.environ), flush=True)
    with tempfile.TemporaryDirectory(prefix="spotdesk-ffmpeg-source-", dir=os.environ["RUNNER_TEMP"]) as folder:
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
        jobs = str(min(os.cpu_count() or 2, 4))
        for name, *_ in SOURCES[:-1]:
            source = sources[name]
            if name == "libvorbis-1.3.7":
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
            args = ["./configure", "--prefix=" + str(prefix), "--disable-shared", "--enable-static"]
            if name.startswith("lame-"):
                args += ["--disable-frontend", "--disable-decoder", "--disable-gtktest"]
            if name.startswith("opus-"):
                args += ["--disable-extra-programs", "--disable-doc"]
            run(args, source, env)
            run(["make", "-j" + jobs], source, env)
            run(["make", "install"], source, env)
        ffmpeg = sources["ffmpeg-9.1"]
        # Explicit minimal media scope. Enable a small set of native codecs
        # and containers for typical local audio and the existing JPEG fixture.
        args = [
            "./configure", "--prefix=" + str(prefix), "--cc=/usr/bin/clang",
            "--pkg-config=" + pkg_config, "--pkg-config-flags=--static",
            "--extra-cflags=" + env["CPPFLAGS"] + " " + env["CFLAGS"],
            "--extra-ldflags=" + env["LDFLAGS"],
            "--disable-autodetect", "--disable-network", "--disable-shared",
            "--enable-static", "--disable-everything", "--disable-doc",
            "--disable-debug", "--disable-ffplay", "--disable-avdevice",
            "--enable-gpl", "--enable-version3",
            "--enable-libmp3lame", "--enable-libvorbis", "--enable-libopus",
            "--enable-protocol=file,pipe",
            "--enable-demuxer=aac,ac3,aiff,asf,flac,matroska,mov,mp3,ogg,wav,image2",
            "--enable-muxer=adts,flac,ipod,mp4,mp3,ogg,opus,wav,webm,matroska,null,image2",
            "--enable-decoder=aac,aac_latm,ac3,alac,flac,mp3,mp3float,opus,vorbis,wmav1,wmav2,pcm_s16le,pcm_s16be,pcm_s24le,pcm_s24be,pcm_s32le,pcm_f32le,pcm_f64le,pcm_u8,mjpeg,png",
            "--enable-encoder=aac,flac,libmp3lame,libvorbis,libopus,pcm_s16le,mjpeg",
            "--enable-parser=aac,aac_latm,ac3,flac,mpegaudio,opus,vorbis,mjpeg,png",
            "--enable-filter=aformat,aresample,anull,atrim,asetpts,format,scale,null,trim,setpts,color",
            # Existing synthetic cover generation uses a local lavfi input.
            "--enable-avdevice", "--enable-indev=lavfi",
        ]
        run(args, ffmpeg, env)
        run(["make", "-j" + jobs, "ffmpeg", "ffprobe"], ffmpeg, env, timeout=1800)
        for name in ("ffmpeg", "ffprobe"):
            path = ffmpeg / name
            version = capture([str(path), "-version"], env)
            print(version, flush=True)
            if "ffmpeg version 9.1" not in version and "ffprobe version 9.1" not in version:
                raise RuntimeError("Unexpected candidate version")
            arch = capture(["/usr/bin/lipo", "-archs", str(path)], env).strip()
            if arch != "arm64":
                raise RuntimeError(f"Wrong native architecture: {arch}")
            links = capture(["/usr/bin/otool", "-L", str(path)], env)
            print(links, flush=True)
            for line in links.splitlines()[1:]:
                lib = line.strip().split(" (", 1)[0]
                if not lib.startswith(("/usr/lib/", "/System/Library/")):
                    raise RuntimeError(f"Unexpected dynamic library: {lib}")
            with path.open("rb") as file:
                digest = hashlib.file_digest(file, "sha256").hexdigest()
            print("Candidate", name, path.stat().st_size, digest, flush=True)
        for option, banned in (("-filters", ("zmq", "azmq", "drawtext", "subtitles")),
                               ("-protocols", ("http", "https", "tcp", "udp", "tls")),
                               ("-encoders", ("libx264", "libx265"))):
            output = capture([str(ffmpeg / "ffmpeg"), "-hide_banner", option], env)
            print(output, flush=True)
            for name in banned:
                if re.search(r"\b" + name + r"\b", output):
                    raise RuntimeError(f"Unexpected enabled component: {name}")
        env["PATH"] = str(ffmpeg) + ":/usr/bin:/bin:/usr/sbin:/sbin"
        for name in ("ffmpeg", "ffprobe"):
            if Path(shutil.which(name, path=env["PATH"])).resolve() != ffmpeg / name:
                raise RuntimeError("Unexpected executable on private PATH")
        run([sys.executable, "-m", "tools.check_conversion"], Path.cwd(), env, timeout=600)
        print("PASS: native source-pinned local audio candidate and existing offline conversion matrix")
        print("Not a release, not complete source/license clearance, no live providers or managed setup tested.")


if __name__ == "__main__":
    main()
