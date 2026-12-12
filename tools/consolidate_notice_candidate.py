"""Consolidate verified review-only application notices; never a release gate waiver."""
import argparse
import hashlib
import json
from pathlib import Path

from tools.collect_native_notice_evidence import sha
from tools.extend_notice_candidate import verified

BASE = {
    "windows-x64": {
        "THIRD-PARTY-NOTICES.txt": "eb63bbb2af1c7b8943f70f783fb46ecf80a03baa2b302c8b2ad5ba29bc89e447",
        "SOURCE-CANDIDATES.json": "ec9078ca51216825b35c6d506f78fe1feca90f895fb9eb43569e67fd7aa6816e",
    },
    "macos-arm64": {
        "THIRD-PARTY-NOTICES.txt": "28167ac592ed1bb9e0dbc54f90d2704cca5555579cb58ab16f893808daba3cf2",
        "SOURCE-CANDIDATES.json": "7b5cb9fbdc5735a89d5b19693fed10101e69c07fbf1e612c70ab781e8d9ada9b",
    },
}
QT_MANIFEST = "92dad4d55c98673e3faa52408bdb99d09f9854d25ad49a95e7e4077fb7eb3520"
CPYTHON_BLOB = "f1592165b190c355e64c2a47b15713af662071e4"
CPYTHON_PATH = "docs/licenses/CPython-3.13.17-native-reference.txt"
CPYTHON_MAC_MANIFEST = "f68f816184b2edbe9c653b3d1ea33b1a87a263aa30d26ddfe3387deb528344f3"
FTL = "qtbase/src/3rdparty/freetype/docs/FTL.TXT"


def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()


def read_qt(directory):
    manifest = json.loads(verified(directory / "manifest.json", QT_MANIFEST))
    data = {}
    if len(manifest["files"]) != 83:
        raise ValueError("Unexpected Qt source inventory")
    for path, record in manifest["files"].items():
        target = directory / "text" / path
        if target.is_symlink() or not target.resolve(strict=True).is_relative_to(directory):
            raise ValueError("Unsafe Qt evidence path")
        raw = verified(target, record["sha256"])
        if len(raw) != record["bytes"] or blob(raw) != record["blob"] or b"\x00" in raw:
            raise ValueError("Qt source identity mismatch")
        raw.decode("utf-8-sig")
        data[path] = raw
    for target, count in (("windows", 47), ("macos", 45)):
        rows = manifest["targets"][target]["attributions"]
        if len(rows) != count or any(r["unresolved_texts"] for r in rows):
            raise ValueError("Unexpected unresolved Qt attribution")
    return manifest, data


def prepare(base, qt, cpython_mac, output, root=Path(__file__).resolve().parents[1]):
    base, qt, cpython_mac = (p.resolve(strict=True) for p in (base, qt, cpython_mac))
    original = {target: {name: verified(base / target / name, digest)
                         for name, digest in files.items()} for target, files in BASE.items()}
    manifest, qt_data = read_qt(qt)
    cpython = (root / CPYTHON_PATH).read_bytes()
    if blob(cpython) != CPYTHON_BLOB:
        raise ValueError("Unexpected CPython reference blob")
    mac_manifest = json.loads(verified(cpython_mac / "manifest.json", CPYTHON_MAC_MANIFEST))
    for row in mac_manifest["sources"]:
        for item in row["notices"]:
            path = cpython_mac / item["file"]
            if path.is_symlink() or not path.resolve(strict=True).is_relative_to(cpython_mac):
                raise ValueError("Unsafe CPython source notice")
            raw = verified(path, item["sha256"])
            if len(raw) != item["bytes"] or raw not in cpython:
                raise ValueError("CPython archive notice not preserved in tracked reference")
    if any(output.resolve().is_relative_to(p) for p in (base, qt, cpython_mac)):
        raise ValueError("Keep output separate from review inputs")
    output.mkdir(exist_ok=False)
    for target, files in original.items():
        dest = output / target
        dest.mkdir()
        scope = manifest["targets"]["windows" if target == "windows-x64" else "macos"]
        with (dest / "THIRD-PARTY-NOTICES.txt").open("xb") as stream:
            stream.write(files["THIRD-PARTY-NOTICES.txt"])
            stream.write(b"\nQT AND CPYTHON SOURCE NOTICE REVIEW ADDENDUM\n")
            stream.write(b"Candidate only; no complete linked SBOM or distribution clearance.\n")
            stream.write(b"FreeType Project: FTL is the candidate option for the GPLv3 combination.\n")
            stream.write(b"This software uses the FreeType Project (https://www.freetype.org/).\n")
            stream.write(b"This software is based in part on the work of the Independent JPEG Group.\n")
            stream.write(b"CPython references cover both targets conservatively; actual runtime build mapping remains open.\n")
            paths = {FTL}
            for row in scope["attributions"]:
                stream.write(("\nQt attribution: " + row["id"] + "\n"
                              + "License: " + row["license"] + "\n"
                              + "Copyright: " + json.dumps(row["copyright"], ensure_ascii=False) + "\n"
                              + "License texts: " + ", ".join(row["texts"]) + "\n").encode())
                paths.update(row["texts"])
            for path in sorted(paths):
                stream.write(f"\n{'=' * 72}\n{path}\n{'=' * 72}\n".encode())
                stream.write(qt_data[path])
                stream.write(b"\n")
            stream.write(b"\n" + cpython + b"\n")
        sources = json.loads(files["SOURCE-CANDIDATES.json"])
        sources["qt_source_notice_review"] = {
            "manifest_sha256": QT_MANIFEST,
            "source_commits": manifest["source_commits"],
            "spdx_sha256": manifest["spdx_sha256"],
            "scope": scope,
            "files": manifest["files"],
        }
        sources["cpython_source_notice_review"] = {
            "reference_path": CPYTHON_PATH,
            "reference_blob": CPYTHON_BLOB,
            "macos_recipe_archives": mac_manifest["sources"],
        }
        sources["release_gates"] = [
            "Actual final build and corresponding source identity",
            "Complete runtime and per-file attribution review",
            "FFmpeg binary/source pairing with durable source access",
            "MSVC external prerequisite and physical OS acceptance",
            "Owner approval before distribution",
        ]
        (dest / "SOURCE-CANDIDATES.json").write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
        for path in sorted(dest.iterdir()):
            print("CONSOLIDATED", target, path.name, path.stat().st_size, sha(path.read_bytes()), flush=True)
    print("PASS: verified existing review texts and assembled platform candidates; no release clearance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "qt", "cpython_mac", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.base, args.qt, args.cpython_mac, args.output)
