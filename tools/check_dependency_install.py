"""Native provisioning evidence, not an installer."""
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

from spotdesk.dependency_archive import download_verified
from spotdesk.dependency_install import Asset, Binary, find_installed, install
from tools.check_deno_candidate import BASE, PINS, HOSTS, check_architecture

WIN = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"
PREFIX = "ffmpeg-9.1-essentials_build/bin/"
MAC = "https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1/"
WINDOWS = (
    Asset(WIN, 119467219, "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
          (Binary(PREFIX + "ffmpeg.exe", "ffmpeg.exe", 110590976,
                  "ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07"),
           Binary(PREFIX + "ffprobe.exe", "ffprobe.exe", 110374912,
                  "df0199f606faa88e9ad192732a7c3987acfb647663534c297772e17730611a08"))),
)
MACOS = (
    Asset(MAC + "ffmpeg.zip", 28623086, "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1",
          (Binary("ffmpeg", "ffmpeg", 66848272,
                  "bc18dd239c4e699e080f0d92d3707004a160da54e12f8d4946e4145080143d40"),)),
    Asset(MAC + "ffprobe.zip", 28541295, "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd",
          (Binary("ffprobe", "ffprobe", 66656944,
                  "9f0f5582b5d59c26279309b71fa8d7e2cec23910a2dfb0212e6724f2e18a521d"),)),
)
DENO = {
    "win32": "0c4af03c7512cd49fb3133539a75d4df13359ea4dc60fbf0029c8303ec061b88",
    "darwin": "ae2721a7c8ab143131475fe3c28f36ac8b8a0fc0570821cb441e39e2f9e7f98d",
}


def main():
    key = sys.platform, platform.machine().lower()
    if key not in PINS or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Native CI only")
    with tempfile.TemporaryDirectory(prefix="spotdesk-provision-", dir=os.environ["RUNNER_TEMP"]) as folder:
        root = Path(folder)
        name, member, size, digest, _, _ = PINS[key]
        archive = root / "deno.zip"
        download_verified(BASE + name, archive, size=size, digest=digest, hosts=HOSTS)
        with zipfile.ZipFile(archive) as zipped:
            if zipped.namelist() != [member]:
                raise ValueError("Unexpected Deno archive")
            exe_size = zipped.getinfo(member).file_size
        print("DENO MANIFEST:", member, exe_size, DENO[sys.platform], flush=True)
        archive.unlink()
        deno = Asset(BASE + name, size, digest, (Binary(member, member, exe_size, DENO[sys.platform]),))
        assets = (WINDOWS if sys.platform == "win32" else MACOS) + (deno,)
        hosts = HOSTS | {"ffmpeg.martin-riedl.de"}
        cache = root / "cache"
        cache.mkdir()
        version = "ffmpeg9.1-deno2.9.9"
        progress = []
        path = install(cache, version, assets, hosts, progress=lambda got, total: progress.append((got, total)))
        total = sum(a.size for a in assets)
        assert progress[-1] == (total, total)
        assert find_installed(cache, version, assets, hosts) == path
        def unexpected(*args):
            raise RuntimeError("Unexpected download during reuse")
        assert install(cache, version, assets, hosts, progress=unexpected) == path
        for asset in assets:
            for binary in asset.binaries:
                check_architecture(path / binary.name, sys.platform)
        env = os.environ.copy()
        if sys.platform == "win32":
            windows = Path(os.environ["SystemRoot"])
            system = [windows / "System32", windows]
        else:
            system = [Path(p) for p in ("/usr/bin", "/bin", "/usr/sbin", "/sbin")]
        env["PATH"] = os.pathsep.join(map(str, [path, *system]))
        for name in ("ffmpeg", "ffprobe", "deno"):
            found = shutil.which(name, path=env["PATH"])
            if not found or Path(found).parent.resolve() != path.resolve():
                raise RuntimeError("Wrong executable resolved")
        env["DENO_DIR"] = str(root / "deno-cache")
        subprocess.run([sys.executable, "-m", "tools.check_download"],
                       cwd=Path(__file__).resolve().parents[1], env=env, check=True, timeout=600)
        (path / member).write_bytes(b"corrupted")
        assert find_installed(cache, version, assets, hosts) is None
        print("PASS: native local installation, rehash/reuse, private PATH, loopback and corruption rejection", flush=True)


if __name__ == "__main__":
    main()
