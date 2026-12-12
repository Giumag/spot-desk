"""Retain actual locked application source candidates, never build or execute them."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit
import zipfile

from tools.check_source_availability import NATIVE, MAX_BYTES
from tools.collect_native_notice_evidence import fetch
from tools.collect_locked_wheel_notices import ROOT, locked_inputs

REVIEW = {
    "windows-x64/SOURCE-CANDIDATES.json": "fb77437ab6b17dad9563ff0970cd7d20c80d35fb7bc162af7565cb143705a6e5",
    "windows-x64/THIRD-PARTY-NOTICES.txt": "937ea24ec41ecbf649c0a9e3f322312fa0ce4ac8df97755a495a2d9559276305",
    "macos-arm64/SOURCE-CANDIDATES.json": "72ae03544446ad31341f9d40333778d8d33efcd56fe15ee4532da27120a4f9f9",
    "macos-arm64/THIRD-PARTY-NOTICES.txt": "01d362732c8c6c35f5cafc0dda46378ba2e097382cb4246d9e76c75fc0aa79a2",
}
RECIPES = {
    "application-main": "7e4d210757176d4dfa68db73c60a80972b33601b",
    "distribution-review": "c4797f6b742ba83f5f210863839739f16a4d18f0",
}
HOSTS = {"files.pythonhosted.org", "download.qt.io", "www.python.org",
         "ftp.gnu.org", "www.bytereef.org", "static.crates.io"}


def identity(path):
    with path.open("rb") as stream:
        return {"bytes": path.stat().st_size,
                "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}


def plan(review):
    for name, digest in REVIEW.items():
        if identity(review / name)["sha256"] != digest:
            raise ValueError(f"Altered review input: {name}")
    rows = {}
    locked = locked_inputs(ROOT)
    data = {}
    def add(group, filename, url, digest, size=None):
        parsed = urlsplit(url)
        if (not re.fullmatch(r"[A-Za-z0-9_.+-]+", filename)
                or filename in (".", "..") or parsed.scheme != "https"
                or parsed.netloc not in HOSTS or parsed.query or parsed.fragment
                or parsed.path.rsplit("/", 1)[-1] != filename
                or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or (size is not None and not 0 < size <= MAX_BYTES)):
            raise ValueError(f"Unexpected source pin: {filename}")
        path = f"sources/{group}/{filename}"
        row = {"url": url, "sha256": digest, "expected_bytes": size}
        if parsed.netloc == "download.qt.io":
            # Official Qt mirror, observed in run 48976340701 and listed
            # at https://download.qt.io/static/mirrorlist/ . Keep the
            # original upstream URL and the unchanged source hash.
            row["download_url"] = "https://ftp.fau.de/qtproject" + parsed.path
        if path in rows and rows[path] != row:
            raise ValueError(f"Conflicting source pin: {path}")
        rows[path] = row
    for target in ("windows-x64", "macos-arm64"):
        payload = json.loads((review / target / "SOURCE-CANDIDATES.json").read_bytes())
        lock = f"requirements-build-{target}.lock"
        if identity(ROOT / lock)["sha256"] != payload["lock_sha256"]:
            raise ValueError(f"Altered lock: {lock}")
        expected = {key for key, names in locked.items() if lock in names}
        actual = {(r["name"], r["version"], r["wheel_sha256"]) for r in payload["inputs"]}
        if actual != expected or len(actual) != len(payload["inputs"]):
            raise ValueError(f"Review does not match lock: {target}")
        missing = set()
        for row in payload["inputs"]:
            sources = row["source_candidates"]
            if not sources:
                missing.add(row["name"])
            for source in sources:
                if source.get("yanked"):
                    raise ValueError("Yanked source")
                add("python-sdists", source["filename"], source["url"], source["sha256"])
        if missing != {"pyside6-essentials", "shiboken6"}:
            raise ValueError(f"Unexpected missing sdist: {missing}")
        data[target] = payload
    for filename, base, digest in NATIVE:
        add("native", filename, base + filename, digest)
    windows = data["windows-x64"]
    macos = data["macos-arm64"]
    if windows["native_review"]["rust_crates"] != macos["native_review"]["rust_crates"]:
        raise ValueError("Unexpected Rust candidate differences")
    for row in windows["native_review"]["rust_crates"]:
        add("rust-lock-candidates", f'{row["name"]}-{row["version"]}.crate',
            row["url"], row["sha256"], row["bytes"])
    for row in macos["cpython_source_notice_review"]["macos_recipe_archives"]:
        add("native", row["url"].rsplit("/", 1)[-1], row["url"],
            row["archive_sha256"], row["bytes"])
    counts = {group: sum(p.startswith(f"sources/{group}/") for p in rows)
              for group in ("python-sdists", "native", "rust-lock-candidates")}
    if counts != {"python-sdists": 72, "native": 7, "rust-lock-candidates": 101}:
        raise ValueError(f"Unexpected source candidate set: {counts}")
    return rows, counts


def retain(review, output):
    rows, counts = plan(review)
    with tempfile.TemporaryDirectory(prefix="spotdesk-application-source-",
                                     dir=output.parent) as folder:
        root = Path(folder)
        files = {f"review/{name}": review / name for name in REVIEW}

        def download(item):
            name, row = item
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            url = row.get("download_url", row["url"])
            data = fetch(url, {urlsplit(url).netloc}, MAX_BYTES,
                         row["sha256"], row["expected_bytes"])
            with dest.open("xb") as stream:
                stream.write(data)
            print("RETAIN", name, len(data), flush=True)
            return name, dest

        with ThreadPoolExecutor(max_workers=4) as pool:
            files.update(pool.map(download, sorted(rows.items())))
        for label, commit in RECIPES.items():
            dest = root / f"{label}.tar"
            subprocess.run(["git", "archive", "--format=tar", "--output=" + str(dest), commit],
                           cwd=ROOT, check=True, timeout=60)
            files[f"recipes/{dest.name}"] = dest
        manifest = {
            "scope": "Review only: locked source inputs and native candidates, not a complete corresponding-source offer",
            "notice_evidence_run": 48975081593,
            "recipes": RECIPES,
            "counts": counts,
            "source_origins": rows,
            "open": ["exact final frozen payload and native correspondence",
                     "curl-impersonate and transitive native build sources",
                     "Rust feature/toolchain/stdlib correspondence",
                     "Qt/PySide/CPython/Pillow native build correspondence",
                     "FFmpeg final binary/source pairing, installer and physical acceptance",
                     "durable public source access and explicit owner approval"],
            "files": {name: identity(path) for name, path in sorted(files.items())},
        }
        candidate = root / "application-source-candidate.zip"
        with zipfile.ZipFile(candidate, "x", compression=zipfile.ZIP_STORED) as archive:
            for name, path in sorted(files.items()):
                archive.write(path, name)
            archive.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        with zipfile.ZipFile(candidate) as archive:
            names = archive.namelist()
            if (len(names) != len(files) + 1 or set(names) != set(files) | {"manifest.json"}
                    or json.loads(archive.read("manifest.json")) != manifest):
                raise ValueError("Unexpected candidate ZIP entries")
            for name, expected in manifest["files"].items():
                with archive.open(name) as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if archive.getinfo(name).file_size != expected["bytes"] or digest != expected["sha256"]:
                    raise ValueError(f"Candidate ZIP mismatch: {name}")
        # Keep the archive only after a successful round trip, never replace an existing file.
        import shutil
        with candidate.open("rb") as stream, output.open("xb") as dest:
            shutil.copyfileobj(stream, dest)
    print("PASS: retained application source candidate", counts, identity(output), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    retain(args.review, args.output)


if __name__ == "__main__":
    main()
