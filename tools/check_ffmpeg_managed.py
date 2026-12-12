"""CI-only managed install of the locally compiled FFmpeg candidate.

Only the unpublished FFmpeg ZIP transport is substituted. Deno uses its
existing vendor pin; extraction, generation checks and worker runtime
validation use the production implementation. No production pin changes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from unittest.mock import patch
import zipfile

from spotdesk import dependency_install, dependency_runtime
from spotdesk.dependency_archive import _copy_verified
from spotdesk.dependency_install import Asset, Binary
from spotdesk.dependency_manifest import HOSTS, native_assets

VERSION = "ffmpeg9.1-source-probe-deno2.9.9"
FIXTURE_URL = "https://github.com/Giumag/spot-desk/diagnostic-only/ffmpeg.zip"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def assets_for(manifest):
    candidate = Asset(FIXTURE_URL, manifest["size"], manifest["digest"],
                      tuple(Binary(**row) for row in manifest["binaries"]))
    deno = native_assets()[-1]
    return candidate, deno


def child(manifest_file, directory, fmt, rate):
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    assets = assets_for(manifest)
    # Runtime validates the same pinned fixture generation as the installer.
    # This process is disposable and no app manifest is edited.
    with patch.object(dependency_runtime, "VERSION", VERSION), \
            patch.object(dependency_runtime, "native_assets", return_value=assets):
        dependency_runtime.activate(directory)
        ffmpeg = dependency_runtime.managed_ffmpeg()
        if dependency_runtime.validate_runtime(ffmpeg) != ffmpeg:
            raise RuntimeError("Managed runtime validation failed")
        for binary in ("ffmpeg", "ffprobe", "deno"):
            actual = shutil.which(binary)
            expected = directory / (binary + (".exe" if os.name == "nt" else ""))
            if not actual or Path(actual).resolve() != expected.resolve():
                raise RuntimeError("Unexpected executable on managed PATH")
        from tools import check_download
        sys.argv = ["check_download", "--format", fmt, "--bitrate", rate]
        check_download.main()
        if dependency_runtime.validate_runtime(ffmpeg) != ffmpeg:
            raise RuntimeError("Managed generation changed after download")


def pack_candidate(root, ffmpeg):
    """Package the exact built binary pair; do not install or download Deno."""
    root = root.resolve(strict=True)
    ffmpeg = ffmpeg.resolve(strict=True)
    if ffmpeg.parent != root:
        raise RuntimeError("Unexpected build directory")
    archive = root / "ffmpeg-managed-candidate.zip"
    members = []
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as output:
        for name in ("ffmpeg", "ffprobe"):
            name += ".exe" if os.name == "nt" else ""
            binary = ffmpeg / name
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o755) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            output.writestr(info, binary.read_bytes(), compresslevel=6)
            members.append({"member": name, "name": name, "size": binary.stat().st_size,
                            "digest": sha(binary)})
    manifest = {"size": archive.stat().st_size, "digest": sha(archive), "binaries": members}
    print("LOCAL CANDIDATE ZIP", json.dumps(manifest, sort_keys=True), flush=True)
    manifest_file = root / "managed-candidate.json"
    with manifest_file.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, sort_keys=True)
    with zipfile.ZipFile(archive) as source:
        if source.namelist() != [row["member"] for row in members]:
            raise RuntimeError("Unexpected candidate ZIP entries")
        for row in members:
            with source.open(row["member"]) as stream:
                _copy_verified(stream, None, row["size"], row["digest"])
    return archive, manifest_file, manifest


def main(root, ffmpeg):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Native disposable CI only")
    root = root.resolve(strict=True)
    archive, manifest_file, manifest = pack_candidate(root, ffmpeg)
    members = manifest["binaries"]
    assets = assets_for(manifest)
    managed_root = root / "managed-fixture"
    managed_root.mkdir()
    original_download = dependency_install.download_verified
    transfers = []

    def fixture_download(url, target, *, size, digest, hosts, cancelled, progress):
        transfers.append(url)
        if url != FIXTURE_URL:
            return original_download(url, target, size=size, digest=digest, hosts=hosts,
                                     cancelled=cancelled, progress=progress)
        # Substitute local bytes only for the unpublished archive, retaining
        # exact size/hash checks and the installer's real extraction path.
        with archive.open("rb") as source, target.open("xb") as dest:
            _copy_verified(source, dest, size, digest, cancelled=cancelled, progress=progress)

    with patch.object(dependency_install, "download_verified", side_effect=fixture_download):
        directory = dependency_install.install(managed_root, VERSION, assets, HOSTS)
        if transfers != [asset.url for asset in assets]:
            raise RuntimeError("Unexpected initial transfer sequence")
        if dependency_install.install(managed_root, VERSION, assets, HOSTS) != directory:
            raise RuntimeError("Managed generation was not reused")
        if len(transfers) != len(assets):
            raise RuntimeError("Unexpected transfer on reuse")
    if dependency_install.find_installed(managed_root, VERSION, assets, HOSTS) != directory:
        raise RuntimeError("Could not rediscover verified generation")
    print("PASS: actual managed install, verified ZIP extraction and offline reuse", flush=True)
    env = dict(os.environ, DENO_DIR=str(root / "managed-deno-cache"),
               DENO_DISABLE_NODE_SHIM="1")
    from spotdesk.audio import BITRATES
    for fmt, rates in BITRATES.items():
        rate = "auto" if fmt == "mp3" else ("128k" if rates else "disable")
        subprocess.run([sys.executable, "-m", "tools.check_ffmpeg_managed",
                        "--child", str(manifest_file), str(directory), fmt, rate],
                       check=True, env=env, timeout=180)
    deno = directory / ("deno.exe" if os.name == "nt" else "deno")
    if deno.lstat().st_nlink != 1:
        raise RuntimeError("Deno single-link check failed")
    if dependency_install.find_installed(managed_root, VERSION, assets, HOSTS) != directory:
        raise RuntimeError("Generation integrity changed after use")
    # Disposable test generation only: intentionally corrupt a binary and
    # confirm that discovery and worker validation both fail closed.
    victim = directory / members[1]["name"]
    with victim.open("ab") as output:
        output.write(b"controlled corruption")
    if dependency_install.find_installed(managed_root, VERSION, assets, HOSTS) is not None:
        raise RuntimeError("Corrupt generation accepted")
    with patch.object(dependency_runtime, "VERSION", VERSION), \
            patch.object(dependency_runtime, "native_assets", return_value=assets):
        dependency_runtime.activate(directory)
        try:
            dependency_runtime.validate_runtime(dependency_runtime.managed_ffmpeg())
        except ValueError:
            pass
        else:
            raise RuntimeError("Worker accepted corrupt generation")
    if not directory.is_dir() or not (directory / ".ready").is_file():
        raise RuntimeError("Corrupt generation was unexpectedly deleted")
    print("PASS: six managed loopback cases, explicit runtime, corruption refusal and preservation",
          flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--child":
        child(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], sys.argv[5])
    elif len(sys.argv) == 3:
        main(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        raise SystemExit("CI fixture arguments required")
