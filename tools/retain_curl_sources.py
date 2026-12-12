"""Retain the curl-impersonate recipe and its nine pinned dependency sources."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from tools.collect_native_notice_evidence import fetch
from tools.retain_application_sources import identity

PINS = [
    [
        "curl-curl-8_23_0.tar.gz",
        "https://github.com/curl/curl/archive/curl-8_23_0.tar.gz",
        "d0605d5883124ef5ae64c6d2b307e1417c482b362583b57491fdf37d9a99a792"
    ],
    [
        "boringssl-156c7b75ae9b8c3b3f847acf264f17594c3859fb.zip",
        "https://github.com/google/boringssl/archive/156c7b75ae9b8c3b3f847acf264f17594c3859fb.zip",
        "450e169b284697c6eafe523cb7679f4221fbe1a0993f773a566c33b188762844"
    ],
    [
        "brotli-1.2.1.tar.gz",
        "https://github.com/google/brotli/archive/refs/tags/v1.2.1.tar.gz",
        "98d35d11a78dc453aebb7d10c3748f3f73ff78c8267c0dc697b8631f67bf7e8f"
    ],
    [
        "nghttp2-1.63.0.tar.bz2",
        "https://github.com/nghttp2/nghttp2/releases/download/v1.63.0/nghttp2-1.63.0.tar.bz2",
        "607b174554d22a828bc532d1d734fe0f729b5d5ed207f2f12e96a62e83f29c55"
    ],
    [
        "ngtcp2-1.20.0.tar.bz2",
        "https://github.com/ngtcp2/ngtcp2/releases/download/v1.20.0/ngtcp2-1.20.0.tar.bz2",
        "871ec97ad86803cf312901b0c393b0ee70163e25a87c9b2894d1234341ce4e97"
    ],
    [
        "nghttp3-1.15.0.tar.bz2",
        "https://github.com/nghttp3/nghttp3/releases/download/v1.15.0/nghttp3-1.15.0.tar.bz2",
        "c6c491a52804814098e446630e6efc459afc0d3da7952ffe6cbdc0b3f99b2b62"
    ],
    [
        "zlib-1.3.1.tar.gz",
        "https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.gz",
        "9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23"
    ],
    [
        "zstd-1.5.7.tar.gz",
        "https://github.com/facebook/zstd/releases/download/v1.5.7/zstd-1.5.7.tar.gz",
        "eb33e51f49a15e023950cd7825ca74a4a2b43db8354825ac24fc1b7ee09e6fa3"
    ],
    [
        "c-ares-1.34.9.tar.gz",
        "https://github.com/c-ares/c-ares/releases/download/v1.34.9/c-ares-1.34.9.tar.gz",
        "9364b70a12eb59a06830fb488d9357f90100dff0d98b23ea3593a183d43e6f2f"
    ]
]
REPOS = (
    ("curl-impersonate", "lexiforest/curl-impersonate", "98de20ee6b6ca6f755d59bc502f819079a3c94ac"),
    ("curl-cffi", "lexiforest/curl_cffi", "ae03f3702678b76a2500746e1a5a7ccd1d7f6302"),
)
HOSTS = {"github.com", "codeload.github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output = parser.parse_args().output.resolve()
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp)
        files = {}
        origins = {}
        for label, repo, commit in REPOS:
            # Fetch Git objects only. Never check out or execute upstream code.
            bare = root / (label + ".git")
            subprocess.run(["git", "init", "--bare", str(bare)], check=True)
            git = ["git", "--git-dir", str(bare)]
            url = "https://github.com/" + repo + ".git"
            subprocess.run([*git, "fetch", "--no-tags", "--depth=1", url, commit],
                           check=True, timeout=180)
            got = subprocess.check_output([*git, "rev-parse", "FETCH_HEAD"], text=True).strip()
            if got != commit:
                raise ValueError(f"Unexpected source commit: {label}")
            # git archive does not include submodule contents. Reject unaccounted
            # gitlinks rather than silently presenting an incomplete recipe.
            tree = subprocess.check_output([*git, "ls-tree", "-r", commit], text=True)
            if any(line.startswith("160000 ") for line in tree.splitlines()):
                raise ValueError(f"Unaccounted submodule in {label}")
            if label == "curl-impersonate":
                blob = subprocess.check_output([*git, "rev-parse", commit + ":CMakeLists.txt"],
                                               text=True).strip()
                if blob != "ca3f86cd96d075514a7300e4fca0bbef3aba66e3":
                    raise ValueError("Unexpected upstream recipe")
            dest = root / (label + ".tar")
            subprocess.run([*git, "archive", "--format=tar", "--output=" + str(dest), commit],
                           check=True, timeout=60)
            name = "recipes/" + dest.name
            files[name] = dest
            origins[name] = {"url": url, "commit": commit}
        for filename, url, expected in PINS:
            dest = root / filename
            data = fetch(url, HOSTS, 256 * 1024 * 1024, expected)
            with dest.open("xb") as stream:
                stream.write(data)
            name = "sources/" + filename
            files[name] = dest
            origins[name] = {"url": url, "sha256": expected}
            print("RETAIN", filename, len(data), expected, flush=True)
        manifest = {
            "scope": "Source candidate for curl-cffi 0.17.0 and curl-impersonate 2.3.1 desktop recipe",
            "source_origins": origins,
            "files": {name: identity(path) for name, path in sorted(files.items())},
            "open": ["exact macOS static archive incorporation and final frozen identity",
                     "complete final application notices and corresponding source access"],
        }
        candidate = root / "curl-source-candidate.zip"
        with zipfile.ZipFile(candidate, "x", compression=zipfile.ZIP_STORED) as archive:
            for name, path in sorted(files.items()):
                archive.write(path, name)
            archive.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        with zipfile.ZipFile(candidate) as archive:
            names = archive.namelist()
            if len(names) != 12 or set(names) != set(files) | {"manifest.json"}:
                raise ValueError("Unexpected archive members")
            if json.loads(archive.read("manifest.json")) != manifest:
                raise ValueError("Manifest mismatch")
            for name, expected in manifest["files"].items():
                with archive.open(name) as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if digest != expected["sha256"] or archive.getinfo(name).file_size != expected["bytes"]:
                    raise ValueError(f"Source ZIP mismatch: {name}")
        import shutil
        with candidate.open("rb") as source, output.open("xb") as dest:
            shutil.copyfileobj(source, dest)
    print("PASS: retained nine pinned source archives and two recipe snapshots", identity(output), flush=True)


if __name__ == "__main__":
    main()
