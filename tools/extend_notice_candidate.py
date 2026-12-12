"""Extend the already verified review payload using exact native notice evidence."""
import argparse
import hashlib
import json
from pathlib import Path

from tools.collect_native_notice_evidence import sha

NATIVE_MANIFEST = "443b26d0fd724c144bf345e0ce92e9e8f506e529337799f692b5816f0afeeb18"
BASE = {
    "windows-x64": {
        "THIRD-PARTY-NOTICES.txt": "842a0413a6954118a169fb60f8301d215d17545347bdb379ef88e7d71e462803",
        "SOURCE-CANDIDATES.json": "f606663de27acdf20bda5579dc0f939accdfee620316a3d93c8fee6fc524cf59",
    },
    "macos-arm64": {
        "THIRD-PARTY-NOTICES.txt": "027d2a074d72843ded3d6e841f9b9a59c23924b6080e583da4bded51dfb9cb9d",
        "SOURCE-CANDIDATES.json": "5a14045d568a51cfd3674330fdd3c6a7585d12b2d28b3509f3a494461576aff6",
    },
}


def verified(path, digest):
    data = path.read_bytes()
    if sha(data) != digest:
        raise ValueError(f"Evidence identity mismatch: {path.name}")
    return data


def prepare(base, evidence, output):
    base, evidence = base.resolve(strict=True), evidence.resolve(strict=True)
    manifest = json.loads(verified(evidence / "manifest.json", NATIVE_MANIFEST))
    curl = {r["target"]: r for r in manifest["curl"]}
    rust = manifest["rust"]
    if set(curl) != set(BASE) or len(rust) != 101:
        raise ValueError("Unexpected native notice inventory")
    # Verify everything before writing output; the manifest is pinned to the
    # independently checked CI artifact, not accepted from arbitrary input.
    notices = {}
    for row in [*curl.values(), *rust]:
        for item in row["notices"]:
            path = evidence / item["file"]
            if path.is_symlink() or not path.resolve(strict=True).is_relative_to(evidence):
                raise ValueError("Unsafe notice path")
            data = verified(path, item["sha256"])
            if len(data) != item["bytes"] or b"\x00" in data or item["file"] in notices:
                raise ValueError("Unexpected notice record")
            data.decode("utf-8-sig")
            notices[item["file"]] = data
    base_data = {target: {name: verified(base / target / name, digest)
                          for name, digest in files.items()} for target, files in BASE.items()}
    if any(output.resolve().is_relative_to(source) for source in (base, evidence)):
        raise ValueError("Keep output separate from review inputs")
    output.mkdir(exist_ok=False)
    for target, files in base_data.items():
        dest = output / target
        dest.mkdir()
        with (dest / "THIRD-PARTY-NOTICES.txt").open("xb") as stream:
            stream.write(files["THIRD-PARTY-NOTICES.txt"])
            stream.write(b"\nNATIVE NOTICE REVIEW ADDENDUM (not final release materials)\n")
            stream.write(b"curl release: Windows DLL byte-identical; macOS static linkage not established.\n")
            stream.write(b"Rust: conservative full lock, including possible build-only and other-target crates.\n")
            stream.write(b"Missing crate text: wit-bindgen-rt 0.39.0. Actual target/features and Rust stdlib notices remain open.\n")
            for row in [curl[target], *rust]:
                name = row["target"] if "target" in row else row["name"] + " " + row["version"]
                for item in row["notices"]:
                    stream.write(f"\n{'=' * 72}\n{ name } | {item['path']}\n{'=' * 72}\n".encode())
                    stream.write(notices[item["file"]])
                    stream.write(b"\n")
        sources = json.loads(files["SOURCE-CANDIDATES.json"])
        sources["native_review"] = {
            "scope": manifest["scope"],
            "manifest_sha256": NATIVE_MANIFEST,
            "curl_release": curl[target],
            "rust_lock_blob": manifest["rust_lock_blob"],
            "rust_crates": rust,
        }
        (dest / "SOURCE-CANDIDATES.json").write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")
        for path in sorted(dest.iterdir()):
            print("EXTENDED PAYLOAD", target, path.name, path.stat().st_size, sha(path.read_bytes()), flush=True)
    print("PASS: verified review inputs and appended native text; no release clearance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.base, args.evidence, args.output)
