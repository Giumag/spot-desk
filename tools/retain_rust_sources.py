"""Retain the actual upstream Rust stdlib source and release notice texts."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tarfile
import tempfile
import tomllib
import zipfile

from tools.collect_native_notice_evidence import fetch
from tools.retain_application_sources import identity

VERSION = "1.100.0"
COMMIT = "0ef1bc386059596dada8fb65b50425aab2ea637a"
HOSTS = {"static.rust-lang.org"}
CHANNEL = f"https://static.rust-lang.org/dist/channel-rust-{VERSION}.toml"
TARGETS = ("x86_64-pc-windows-msvc", "aarch64-apple-darwin")
WHEELS = {
    TARGETS[0]: {"job": 135557550200,
                 "sha256": "d34c0d4dd4a318f2be788a60a972c3a1ed5da0155a7c06d6dd810dc5d60ad704"},
    TARGETS[1]: {"job": 135557550293,
                 "sha256": "639a51931869c0594d8723b2f529c547db1aa33dc9571d001dc205d896170c08"},
}


def release_input(manifest, package, target):
    row = manifest["pkg"][package]["target"][target]
    url, digest = row["xz_url"], row["xz_hash"]
    filename = f"{package}-{VERSION}" + ("" if target == "*" else "-" + target) + ".tar.xz"
    if (row["available"] is not True
            or not re.fullmatch(r"https://static\.rust-lang\.org/dist/\d{4}-\d{2}-\d{2}/" +
                                re.escape(filename), url)
            or not re.fullmatch(r"[a-f0-9]{64}", digest)):
        raise ValueError(f"Unexpected Rust distribution input: {package} {target}")
    return filename, url, digest


def retain(output):
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp)
        checksum = fetch(CHANNEL + ".sha256", HOSTS, 4096)
        digest = checksum.decode("ascii").split()[0]
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid official manifest checksum")
        channel = fetch(CHANNEL, HOSTS, 4 * 1024 * 1024, digest)
        manifest = tomllib.loads(channel.decode("utf-8"))
        for package in ("rustc", "rust-src"):
            if not manifest["pkg"][package]["version"].startswith(VERSION + " (" + COMMIT[:9] + " "):
                raise ValueError(f"Unexpected Rust release version: {package}")
        files = {}
        origins = {}

        def save(name, data):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            files[name] = path

        save("upstream/channel.toml", channel)
        save("upstream/channel.toml.sha256", checksum)
        filename, url, expected = release_input(manifest, "rust-src", "*")
        save("sources/" + filename, fetch(url, HOSTS, 256 * 1024 * 1024, expected))
        origins["sources/" + filename] = {"url": url, "sha256": expected}
        for target in TARGETS:
            filename, url, expected = release_input(manifest, "rustc", target)
            binary = root / filename
            with binary.open("xb") as stream:
                stream.write(fetch(url, HOSTS, 256 * 1024 * 1024, expected))
            origins[target] = {"url": url, "sha256": expected,
                               "scope": "Compiler package read only for published notices; binary not retained"}
            found = set()
            prefix = PurePosixPath(filename.removesuffix(".tar.xz")) / "rustc/share/doc/rust"
            with tarfile.open(binary, "r:xz") as archive:
                for member in archive:
                    path = PurePosixPath(member.name)
                    if not path.is_relative_to(prefix):
                        continue
                    relative = path.relative_to(prefix)
                    if relative.name not in {"COPYRIGHT.html", "COPYRIGHT-library.html"} and not (
                            len(relative.parts) == 2 and relative.parts[0] == "licenses"):
                        continue
                    if member.isdir():
                        continue
                    if not member.isfile() or not 0 < member.size <= 32 * 1024 * 1024:
                        raise ValueError(f"Unexpected Rust notice: {member.name}")
                    if any(part in (".", "..") for part in relative.parts):
                        raise ValueError("Unsafe notice path")
                    with archive.extractfile(member) as stream:
                        data = stream.read(member.size + 1)
                    if len(data) != member.size:
                        raise ValueError("Truncated Rust notice")
                    data.decode("utf-8")
                    save(f"notices/{target}/{relative.as_posix()}", data)
                    found.add(relative.as_posix())
            binary.unlink()
            if not {"COPYRIGHT.html", "COPYRIGHT-library.html"} <= found or not any(
                    name.startswith("licenses/") for name in found):
                raise ValueError(f"Missing publisher copyright material: {target}")
            print("RETAIN", target, len(found), "publisher notice files", flush=True)

        index = {"scope": "Rust standard library source and publisher notices for locked Pydantic wheels",
                 "version": VERSION, "commit": COMMIT, "upstream_pydantic_run": 44523393575,
                 "wheels": WHEELS, "origins": origins, "channel_sha256": digest,
                 "files": {name: identity(path) for name, path in sorted(files.items())}}
        candidate = root / "rust-source-notice-candidate.zip"
        with zipfile.ZipFile(candidate, "x", compression=zipfile.ZIP_STORED) as archive:
            for name, path in sorted(files.items()):
                archive.write(path, name)
            archive.writestr("manifest.json", json.dumps(index, indent=2, sort_keys=True) + "\n")
        with zipfile.ZipFile(candidate) as archive:
            names = archive.namelist()
            if len(names) != len(files) + 1 or set(names) != set(files) | {"manifest.json"}:
                raise ValueError("Unexpected archive members")
            if json.loads(archive.read("manifest.json")) != index:
                raise ValueError("Manifest mismatch")
            for name, expected in index["files"].items():
                with archive.open(name) as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if digest != expected["sha256"] or archive.getinfo(name).file_size != expected["bytes"]:
                    raise ValueError(f"Source ZIP mismatch: {name}")
        import shutil
        with candidate.open("rb") as source, output.open("xb") as dest:
            shutil.copyfileobj(source, dest)
    print("PASS: Rust source and exact release notice texts", identity(output), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    retain(parser.parse_args().output.resolve())
