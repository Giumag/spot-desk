"""CI-only validation of the Deno 2.9.9 candidate; not an app installer."""
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch

from spotdesk.dependency_archive import download_verified, extract_single_zip


VERSION = "2.9.9"
BASE = f"https://github.com/denoland/deno/releases/download/v{VERSION}/"
HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
# GitHub REST API immutable release metadata retrieved 2026-12-11.
PINS = {
    ("win32", "amd64"): (
        "deno-x86_64-pc-windows-msvc.zip", "deno.exe",
        44360302, "efdeb5d780faba02b4af2dddaaae6b360c188f97f0e43774df56e0240b7aeade",
        177, "f97ac3a70c009c4bbd57d66ae14eab992019677aa239165136bbb6e40b38a911",
    ),
    ("darwin", "arm64"): (
        "deno-aarch64-apple-darwin.zip", "deno",
        39730351, "09a92f9c78ae8f6215631156dd5585f038aa81f9e20d185d6f8a7dcfe925e17f",
        96, "93db709d6e3e72c2aa901555a53965623715291f82ba7bd2c0501de23d2df48c",
    ),
}


def check_architecture(binary, system):
    with binary.open("rb") as stream:
        header = stream.read(64)
        if system == "win32":
            if len(header) != 64 or header[:2] != b"MZ":
                raise ValueError("Not a PE executable")
            offset = struct.unpack_from("<I", header, 60)[0]
            if not 64 <= offset <= 1024 * 1024:
                raise ValueError("Invalid PE header offset")
            stream.seek(offset)
            pe = stream.read(26)
            if (len(pe) != 26 or pe[:4] != b"PE\0\0"
                    or struct.unpack_from("<H", pe, 4)[0] != 0x8664
                    or struct.unpack_from("<H", pe, 24)[0] != 0x20B):
                raise ValueError("Not a native x64 PE executable")
        elif system == "darwin":
            if (len(header) != 64 or header[:4] != b"\xcf\xfa\xed\xfe"
                    or struct.unpack_from("<I", header, 4)[0] != 0x0100000C
                    or struct.unpack_from("<I", header, 12)[0] != 2):
                raise ValueError("Not a native ARM64 Mach-O executable")
        else:
            raise ValueError("Unsupported operating system")


def main():
    key = sys.platform, platform.machine().lower()
    if key not in PINS:
        raise RuntimeError(f"Unsupported Deno probe target: {key}")
    if not os.environ.get("GITHUB_ACTIONS") or not os.environ.get("RUNNER_TEMP"):
        raise RuntimeError("Run this candidate probe only on a native CI runner")
    name, member, size, digest, checksum_size, checksum_digest = PINS[key]
    root = Path(tempfile.mkdtemp(prefix="spotdesk-deno-", dir=os.environ["RUNNER_TEMP"]))
    archive = root / name
    checksum = root / (name + ".sha256sum")
    binary = root / member
    download_verified(BASE + checksum.name, checksum, size=checksum_size,
                      digest=checksum_digest, hosts=HOSTS)
    # Accept only an unambiguous digest published in the vendor checksum file.
    raw = checksum.read_bytes()
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    found = re.findall(r"(?i)(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text)
    if [value.lower() for value in found] != [digest]:
        raise ValueError("Vendor checksum does not match the REST API pin")
    download_verified(BASE + name, archive, size=size, digest=digest, hosts=HOSTS)
    executable_digest = extract_single_zip(
        archive, binary, size=size, digest=digest, member=member,
        max_uncompressed=256 * 1024 * 1024)
    check_architecture(binary, sys.platform)
    if sys.platform == "darwin":
        binary.chmod(0o700)
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(binary)],
                       check=True, timeout=30)
        subprocess.run(["/usr/bin/otool", "-L", str(binary)], check=True, timeout=30)
    archive.unlink()
    checksum.unlink()
    os.environ["DENO_DIR"] = str(root / "deno-cache")
    os.environ["PATH"] = str(root) + os.pathsep + os.environ.get("PATH", "")
    if Path(shutil.which("deno") or "").resolve() != binary.resolve():
        raise RuntimeError("Deno on PATH does not resolve to the validated binary")
    output = subprocess.check_output(
        [str(binary), "eval", "console.log(21 * 2)"],
        cwd=root, text=True, timeout=30)
    if output.strip() != "42":
        raise RuntimeError("Deno evaluation failed")
    from yt_dlp.utils._jsruntime import DenoJsRuntime
    from spotdl.providers.audio.base import AudioProvider

    runtime = DenoJsRuntime(str(binary)).info
    if runtime is None or not runtime.supported or runtime.version != VERSION:
        raise RuntimeError(f"yt-dlp rejected the validated Deno: {runtime}")
    # Prove explicit upstream options take priority over an existing cache
    # without creating or executing a fake binary in the user's spotDL cache.
    cached = {"js_runtimes": {"deno": {"path": str(root / "not-validated")}}}
    with patch("spotdl.providers.audio.base.get_local_deno_yt_dlp_options", return_value=cached):
        provider = AudioProvider(yt_dlp_args=shlex.join(["--js-runtimes", f"deno:{binary}"]))
        chosen = provider.audio_handler.params["js_runtimes"]["deno"]["path"]
        if Path(chosen).resolve() != binary.resolve():
            raise RuntimeError("Explicit Deno path did not override spotDL cache")
    with Path(os.environ["GITHUB_PATH"]).open("a", encoding="utf-8") as path_file:
        path_file.write(str(root) + "\n")
    print(f"PASS: Deno {VERSION}, {key}, archive bytes={size}, "
          f"archive SHA-256={digest}, executable SHA-256={executable_digest}; "
          "vendor checksum, architecture, evaluation and explicit upstream path verified.")


if __name__ == "__main__":
    main()
