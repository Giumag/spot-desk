"""Record the exact native build inputs and output identities, not binaries.

A hash inventory is evidence for review, not proof of licensing or security.
Run after the actual build, with its own pip installation report.
"""
import argparse
from hashlib import file_digest
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import re
import ssl
import sqlite3
import sys
from urllib.parse import urlsplit

from PySide6.QtCore import qVersion


def normalized(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def wheel_inputs(report):
    result = {}
    for item in report["install"]:
        name = normalized(item["metadata"]["name"])
        version = item["metadata"]["version"]
        info = item["download_info"]
        url = urlsplit(info["url"])
        digest = info["archive_info"]["hashes"]["sha256"]
        if (url.scheme != "https" or url.netloc != "files.pythonhosted.org"
                or url.query or url.fragment or not url.path.endswith(".whl")
                or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise ValueError(f"Unverified wheel origin or digest: {name}")
        if name in result or metadata.version(name) != version:
            raise ValueError(f"Installed distribution mismatch: {name}")
        result[name] = {"version": version, "url": info["url"], "sha256": digest}
    if not result:
        raise ValueError("Empty wheel installation report")
    return result


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def output_files(bundle):
    bundle = bundle.resolve(strict=True)
    records = []
    for path in sorted(bundle.rglob("*")):
        name = path.relative_to(bundle).as_posix()
        if path.is_symlink():
            target = path.readlink()
            if target.is_absolute() or not path.resolve(strict=True).is_relative_to(bundle):
                raise ValueError(f"External or broken bundle link: {name}")
            records.append({"path": name, "link": str(target)})
        elif path.is_file():
            records.append({"path": name, "bytes": path.stat().st_size, "sha256": digest(path)})
        elif not path.is_dir():
            raise ValueError(f"Unexpected bundle entry: {name}")
    if not records:
        raise ValueError("Empty bundle")
    return records


def check_inputs(wheels):
    """Ensure the platform lock still covers the declared runtime/build pins."""
    from packaging.requirements import Requirement

    root = Path(__file__).resolve().parents[1]
    for filename in ("requirements.txt", "requirements-build.txt", "constraints.txt"):
        for line in (root / filename).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith(("#", "-")):
                continue
            requirement = Requirement(line)
            if requirement.marker is not None and not requirement.marker.evaluate():
                continue
            name = normalized(requirement.name)
            if name not in wheels:
                if filename == "constraints.txt":
                    continue
                raise ValueError(f"Declared build input missing from lock: {name}")
            if not requirement.specifier.contains(wheels[name]["version"], prereleases=True):
                raise ValueError(f"Lock version differs from declared pin: {name}")
    print("PASS: installed wheel versions match declared runtime and build inputs.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pip-report", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check-inputs", action="store_true")
    args = parser.parse_args()
    wheels = wheel_inputs(json.loads(args.pip_report.read_text(encoding="utf-8")))
    check_inputs(wheels)
    if args.check_inputs:
        return
    if args.output is None:
        parser.error("--output is required for build evidence")
    bundle = Path("dist") / ("SpotDeskProbe.app" if sys.platform == "darwin" else "SpotDeskProbe")
    records = output_files(bundle)
    evidence = {
        "commit": os.environ["GITHUB_SHA"],
        "run_id": os.environ["GITHUB_RUN_ID"],
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version,
        "python_runtime": {
            "executable_sha256": digest(Path(sys.executable)),
            "openssl": ssl.OPENSSL_VERSION,
            "sqlite": sqlite3.sqlite_version,
        },
        "qt_runtime": qVersion(),
        "wheels": wheels,
        "bundle": bundle.name,
        "files": records,
    }
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(evidence, file, indent=2, sort_keys=True)
        file.write("\n")
    for name, row in sorted(wheels.items()):
        print("WHEEL", name, row["version"], row["sha256"], row["url"])
    print("BUNDLE", bundle.name, len(records), "entries")
    print("EVIDENCE SHA256", digest(args.output))
    print("REVIEW ONLY: actual build identities; no distribution approval.")


if __name__ == "__main__":
    main()
