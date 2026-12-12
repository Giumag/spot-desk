"""Assemble a review-only notice payload from previously verified locked wheels.

Do not install this candidate as final release material. Native attribution
and release-specific corresponding source URLs are still open gates.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

from tools.collect_locked_wheel_notices import ROOT, LOCKS, locked_inputs

REFERENCES = {
    "LICENSE": None,
    "docs/licenses/GPL-3.0-only.txt": "94a9ed024d3859793618152ea559a168bbcbb5e2",
    "docs/licenses/LGPL-3.0-only.txt": "65c5ca88a67c30becee01c5a8816d964b03862f9",
    "docs/licenses/CPython-3.13.17.txt": "14603b95c2e23b5a4cd6ff93f50348d1817f7638",
    "docs/licenses/curl-impersonate-2.3.1-MIT.txt": "7475f58f66a4e4049d9518476de8447c9647b2eb",
    "docs/licenses/Deno-2.9.9-MIT.txt": "b641c75c0b04ccfddcb1145d2554ab49b6ca9411",
    "docs/licenses/ACE-5.8.2-reference.txt": "27a543f495f6661131c4e3c87cda2b7d5722e2bf",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_notice(directory, row, item, index):
    expected = f"text/{row['name']}-{row['sha256']}/{index:04d}.txt"
    if item["file"] != expected:
        raise ValueError("Unexpected notice path")
    path = directory / expected
    if path.is_symlink() or not path.resolve(strict=True).is_relative_to(directory):
        raise ValueError("Unsafe notice path")
    data = path.read_bytes()
    if len(data) != item["bytes"] or sha(data) != item["sha256"]:
        raise ValueError("Notice identity mismatch")
    data.decode("utf-8-sig")
    return data


def prepare(evidence, output, root=ROOT):
    evidence = evidence.resolve(strict=True)
    manifest = json.loads((evidence / "manifest.json").read_text(encoding="utf-8"))
    expected_locks = {name: sha((root / name).read_bytes()) for name in LOCKS}
    if manifest["locks"] != expected_locks:
        raise ValueError("Wheel notice evidence uses different platform locks")
    expected = locked_inputs(root)
    rows = {}
    for row in manifest["wheels"]:
        key = (row["name"], row["version"], row["sha256"])
        if key in rows or key not in expected or row["locks"] != expected[key]:
            raise ValueError("Unexpected wheel notice record")
        rows[key] = row
    if rows.keys() != expected.keys():
        raise ValueError("Incomplete wheel notice evidence")
    if output.resolve().is_relative_to(evidence):
        raise ValueError("Keep output separate from evidence")
    output.mkdir(exist_ok=False)
    references = {}
    for name, blob in REFERENCES.items():
        data = (root / name).read_bytes()
        if blob and hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest() != blob:
            raise ValueError(f"Unexpected reference license: {name}")
        references[name] = data
    for target in LOCKS:
        platform = "windows-x64" if "windows" in target else "macos-arm64"
        folder = output / platform
        folder.mkdir()
        inventory = []
        header = (
            "SPOTDESK — REVIEW-ONLY ATTRIBUTION CANDIDATE\n"
            "Not approved for distribution. Original SpotDesk source: MIT.\n"
            "Combined application policy: GPL-3.0-only, subject to complete review.\n"
            "These are locked build inputs, not an exact list of frozen components.\n"
            "Do not interpret the ACE historical reference as proof of the derived revision.\n"
            "Qt commercial references are excluded; open-source GPL terms are the candidate.\n"
            "Native component notices, exact source correspondence and release URLs remain open.\n"
        )
        with (folder / "THIRD-PARTY-NOTICES.txt").open("xb") as stream:
            stream.write(header.encode("utf-8"))
            for name, data in references.items():
                stream.write(f"\n{'=' * 72}\nReference: {name}\n{'=' * 72}\n".encode())
                stream.write(data)
                stream.write(b"\n")
            for key, row in sorted(rows.items()):
                if target not in row["locks"]:
                    continue
                notices = []
                for i, item in enumerate(row["notices"]):
                    data = read_notice(evidence, row, item, i)
                    if "licenseref-qt-commercial" in item["path"].lower():
                        continue
                    stream.write(f"\n{'=' * 72}\n{key[0]} {key[1]} | {item['path']}\n{'=' * 72}\n".encode())
                    stream.write(data)
                    stream.write(b"\n")
                    notices.append(item)
                inventory.append({"name": key[0], "version": key[1],
                                  "wheel_sha256": key[2], "notice_count": len(notices),
                                  "source_candidates": row["source_candidates"]})
        (folder / "SOURCE-CANDIDATES.json").write_text(json.dumps({
            "scope": "review only; not a corresponding-source offer",
            "lock_sha256": expected_locks[target],
            "inputs": inventory,
            "open": ["native/transitive attributions", "FFmpeg final source and binary pairing",
                     "release-specific source links", "frozen inventory and installer verification"],
        }, indent=2) + "\n", encoding="utf-8")
        print("NOTICE PAYLOAD", platform, len(inventory),
              sum(r["notice_count"] for r in inventory),
              sha((folder / "THIRD-PARTY-NOTICES.txt").read_bytes()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.evidence, args.output)
