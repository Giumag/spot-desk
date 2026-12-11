"""Diagnostic only: verify versioned macOS ARM64 ZIPs and native conversions."""
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, build_opener

from spotdesk.dependency_archive import (
    _Redirects, _check_url, _copy_verified, extract_single_zip,
)
from tools.check_deno_candidate import check_architecture


BASE = "https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1/"
HOSTS = {"ffmpeg.martin-riedl.de"}
# Exact ZIP checksums read in diagnostic job 149908361564 on 2026-12-11.
PINS = {
    "ffmpeg": "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1",
    "ffprobe": "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd",
}
MAX_COMPRESSED = 128 * 1024 * 1024
MAX_BINARY = 256 * 1024 * 1024


def fetch_candidate(name, archive, digest):
    # The vendor rejected HEAD. Use the normal public GET once; the trusted
    # hash remains fixed and the response size is capped, not trusted as a pin.
    url = BASE + name + ".zip"
    with build_opener(_Redirects(HOSTS)).open(
            Request(url, headers={"Accept-Encoding": "identity",
                                  "User-Agent": "SpotDesk-dependency-probe"}), timeout=30) as response:
        _check_url(response.geturl(), HOSTS)
        if response.status != 200 or response.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("Unexpected ZIP response")
        size = int(response.headers.get("Content-Length", "0"))
        if not 0 < size <= MAX_COMPRESSED:
            raise ValueError("Missing or unexpected archive size")
        with archive.open("xb") as target:
            _copy_verified(response, target, size, digest, deadline=time.monotonic() + 300)
    return size


def main():
    if (sys.platform, platform.machine().lower()) != ("darwin", "arm64"):
        raise RuntimeError("Expected macOS ARM64")
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("CI diagnostic only")
    with tempfile.TemporaryDirectory(prefix="spotdesk-ffmpeg-", dir=os.environ["RUNNER_TEMP"]) as folder:
        root = Path(folder)
        for name, digest in PINS.items():
            archive = root / (name + ".zip")
            binary = root / name
            size = fetch_candidate(name, archive, digest)
            exe_digest = extract_single_zip(archive, binary, size=size, digest=digest,
                                            member=name, max_uncompressed=MAX_BINARY)
            check_architecture(binary, sys.platform)
            binary.chmod(0o700)
            subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "--verbose=2",
                            str(binary)], check=True, timeout=30)
            subprocess.run(["/usr/bin/codesign", "-dv", "--verbose=4", str(binary)],
                           check=True, timeout=30)
            subprocess.run(["/usr/bin/otool", "-L", str(binary)], check=True, timeout=30)
            subprocess.run(["/usr/bin/otool", "-l", str(binary)], check=True,
                           timeout=30, stdout=subprocess.PIPE, text=True)
            print(f"VERIFIED {name}: archive bytes={size} sha256={digest}; "
                  f"executable bytes={binary.stat().st_size} sha256={exe_digest}", flush=True)
            archive.unlink()
        env = os.environ.copy()
        env["PATH"] = os.pathsep.join([str(root), "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
        for name in PINS:
            binary = root / name
            if Path(shutil.which(name, path=env["PATH"]) or "").resolve() != binary.resolve():
                raise RuntimeError("Candidate not first on private PATH")
            version = subprocess.check_output([str(binary), "-version"], cwd=root,
                                              env=env, text=True, timeout=30)
            if not re.match(rf"{name} version 9\.1(?:[- .]|$)", version):
                raise ValueError("Unexpected version")
            if "--enable-nonfree" in version:
                raise ValueError("Nonredistributable build configuration")
            print(version, flush=True)
        subprocess.run([sys.executable, "-m", "tools.check_conversion"],
                       cwd=Path(__file__).resolve().parents[1], env=env,
                       check=True, timeout=600)
        print("PASS: verified macOS ZIPs and native conversion matrix", flush=True)


if __name__ == "__main__":
    main()
