"""Source-only evidence; never compile or publish a binary."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

from tools.probe_ffmpeg_audio import SOURCES, Redirects, approved, fetch_source

FINGERPRINT = "FCF986EA15E6E293A5644F10B4322F04D67658D8"


def fetch_small(url, path):
    approved(url)
    opener = urllib.request.build_opener(Redirects())
    req = urllib.request.Request(url, headers={"User-Agent": "SpotDesk-source-evidence/1.0"})
    with opener.open(req, timeout=60) as response:
        approved(response.geturl())
        data = response.read(1024 * 1024 + 1)
    if not 0 < len(data) <= 1024 * 1024:
        raise RuntimeError("Unexpected signature/key size")
    with path.open("xb") as file:
        file.write(data)
    print("Source evidence", path.name, len(data), hashlib.sha256(data).hexdigest(), flush=True)


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" or not shutil.which("gpg"):
        raise RuntimeError("Disposable CI with GnuPG required")
    with tempfile.TemporaryDirectory(prefix="spotdesk-source-evidence-",
                                     dir=os.environ["RUNNER_TEMP"]) as folder:
        root = Path(folder)
        key = root / "ffmpeg-devel.asc"
        sig = root / "ffmpeg-9.1.tar.xz.asc"
        fetch_small("https://ffmpeg.org/ffmpeg-devel.asc", key)
        fetch_small("https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz.asc", sig)
        home = root / "gnupg"
        home.mkdir(mode=0o700)
        gpg = ["gpg", "--no-options", "--batch", "--homedir", str(home), "--no-auto-key-retrieve"]
        subprocess.run([*gpg, "--import", str(key)], check=True, timeout=30)
        listing = subprocess.check_output([*gpg, "--with-colons", "--list-keys"],
                                          text=True, timeout=30)
        primary = []
        pending = False
        for line in listing.splitlines():
            fields = line.split(":")
            if fields[0] == "pub":
                pending = True
            elif fields[0] == "fpr" and pending:
                primary.append(fields[9])
                pending = False
        if primary != [FINGERPRINT]:
            raise RuntimeError(f"Unexpected release key fingerprint: {primary}")
        for name, url, sha in SOURCES:
            path = fetch_source(root, name, url, sha)
            if name == "ffmpeg-9.1":
                status = subprocess.check_output(
                    [*gpg, "--status-fd", "1", "--verify", str(sig), str(root / (name + ".archive"))],
                    text=True, timeout=60)
                print(status, flush=True)
                valid = [line.split()[2] for line in status.splitlines()
                         if line.startswith("[GNUPG:] VALIDSIG ")]
                if valid != [FINGERPRINT]:
                    raise RuntimeError(f"Unexpected signer: {valid}")
                print("PASS: exact FFmpeg archive publisher PGP signature", flush=True)
            notices = sorted(p for p in path.iterdir() if p.is_file()
                             and p.name.upper().startswith(("COPYING", "LICENSE", "LICENCE",
                                                           "NOTICE", "PATENTS", "COPYRIGHT")))
            if not notices:
                raise RuntimeError(f"No top-level license files for {name}")
            for notice in notices:
                print("LICENSE FILE", name, notice.name, notice.stat().st_size,
                      hashlib.sha256(notice.read_bytes()).hexdigest(), flush=True)
        print("PASS: source archives and top-level license inventory; not full license clearance.")
        print("PQ signature, other publisher signatures, linked toolchain and durable source distribution remain open.")


if __name__ == "__main__":
    main()
