"""Diagnostic only: verify the exact Gyan ZIP, not the runner's FFmpeg."""
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

from spotdesk.dependency_archive import CHUNK, download_verified, _copy_verified
from tools.check_deno_candidate import check_architecture, HOSTS

URL = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"
SIZE = 119467219
DIGEST = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
PREFIX = "ffmpeg-9.1-essentials_build/bin/"
MAX_BINARY = 256 * 1024 * 1024


def main():
    if (sys.platform, platform.machine().lower()) != ("win32", "amd64"):
        raise RuntimeError("Expected Windows x64")
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("CI diagnostic only")
    with tempfile.TemporaryDirectory(prefix="spotdesk-ffmpeg-", dir=os.environ["RUNNER_TEMP"]) as folder:
        root = Path(folder)
        archive = root / "asset.zip"
        download_verified(URL, archive, size=SIZE, digest=DIGEST, hosts=HOSTS)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        with archive.open("rb") as source:
            _copy_verified(source, None, SIZE, DIGEST)
            source.seek(0)
            with zipfile.ZipFile(source) as zipped:
                entries = zipped.infolist()
                names = [entry.orig_filename for entry in entries]
                if len(names) > 10000 or len({name.casefold() for name in names}) != len(names):
                    raise ValueError("Unexpected ZIP listing")
                for info in entries:
                    name = info.orig_filename.rstrip("/")
                    if (not name or "\\" in name or ":" in name or "\x00" in name
                            or any(part in ("", ".", "..") for part in name.split("/"))):
                        raise ValueError("Unsafe ZIP path")
                    mode = stat.S_IFMT(info.external_attr >> 16)
                    if mode not in (0, stat.S_IFREG, stat.S_IFDIR) or info.external_attr & 0x400:
                        raise ValueError("Unsafe ZIP file type")
                print("Verified ZIP member count:", len(entries), flush=True)
                for name in ("ffmpeg.exe", "ffprobe.exe"):
                    info = zipped.getinfo(PREFIX + name)
                    if (info.is_dir() or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                            or info.flag_bits & 1 or not 0 < info.file_size <= MAX_BINARY):
                        raise ValueError("Invalid executable member")
                    target = bin_dir / name
                    count = 0
                    sha = hashlib.sha256()
                    with zipped.open(info) as inp, target.open("xb") as out:
                        while chunk := inp.read(CHUNK):
                            count += len(chunk)
                            if count > info.file_size or count > MAX_BINARY:
                                raise ValueError("Executable exceeds limit")
                            sha.update(chunk)
                            out.write(chunk)
                    if count != info.file_size:
                        raise ValueError("Executable truncated")
                    check_architecture(target, sys.platform)
                    print(f"VERIFIED {name}: bytes={count} sha256={sha.hexdigest()}", flush=True)
                for info in entries:
                    if re.search(r"(?i)(license|copying|readme)", info.filename) and not info.is_dir():
                        print("NOTICE CANDIDATE:", repr(info.filename), info.file_size, flush=True)
        archive.unlink()
        env = os.environ.copy()
        windows = Path(os.environ["SystemRoot"])
        env["PATH"] = os.pathsep.join(map(str, (bin_dir, windows / "System32", windows)))
        for name in ("ffmpeg", "ffprobe"):
            target = bin_dir / (name + ".exe")
            if Path(shutil.which(name, path=env["PATH"]) or "").resolve() != target.resolve():
                raise RuntimeError("Candidate not first on private PATH")
            version = subprocess.check_output([str(target), "-version"], cwd=bin_dir,
                                              env=env, text=True, timeout=30)
            if not re.match(rf"{name} version 9\.1(?:[- .]|$)", version):
                raise ValueError("Unexpected version")
            if "--enable-nonfree" in version:
                raise ValueError("Nonredistributable build configuration")
            print(version, flush=True)
        # Run existing full conversion matrix with the candidate first and
        # without Chocolatey/Homebrew or other runner application directories.
        subprocess.run([sys.executable, "-m", "tools.check_conversion"],
                       cwd=Path(__file__).resolve().parents[1], env=env,
                       check=True, timeout=600)
        print("PASS: verified Gyan ZIP and native conversion matrix", flush=True)


if __name__ == "__main__":
    main()
