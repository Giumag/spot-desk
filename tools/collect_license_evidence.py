"""Collect review-only notice texts and source candidates for audited distributions.

Versions come from native bundle audit logs, not the full installed environment.
PyPI release metadata is evidence of candidate archives, not corresponding-source
or license clearance. No executable, wheel or source archive is uploaded.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib import metadata
import json
from pathlib import Path
import re
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "docs" / "audited-distributions.json"
PREFIXES = ("license", "licence", "copying", "notice", "copyright", "authors")


def normalized(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def notice_files(dist):
    for file in sorted(dist.files or [], key=str):
        parts = [part.lower() for part in file.parts]
        if not parts or ".." in parts or file.is_absolute():
            continue
        if not (parts[-1].startswith(PREFIXES) or
                ("licenses" in parts and any(p.endswith(".dist-info") for p in parts))):
            continue
        if Path(file).suffix.lower() in (".py", ".pyc", ".pyo", ".so", ".dll", ".pyd"):
            continue
        path = Path(dist.locate_file(file))
        if not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        data = path.read_bytes()
        if b"\x00" in data:
            continue
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            continue
        yield str(file).replace("\\", "/"), content, sha256(data).hexdigest()


def source_candidates(requirement):
    name, version = requirement.split("==", 1)
    url = f"https://pypi.org/pypi/{urllib.parse.quote(name)}/{urllib.parse.quote(version)}/json"
    try:
        with urllib.request.urlopen(url, timeout=25) as response:
            release = json.load(response)
        candidates = [
            {"filename": item["filename"], "url": item["url"],
             "sha256": item["digests"]["sha256"], "yanked": item.get("yanked", False)}
            for item in release["urls"] if item["packagetype"] == "sdist"
        ]
        return {"requirement": requirement, "sdists": candidates,
                "project_urls": release["info"].get("project_urls") or {},
                "status": "candidate" if candidates else "manual source review"}
    except (OSError, ValueError, KeyError) as exc:
        return {"requirement": requirement, "status": "metadata unavailable",
                "error_type": type(exc).__name__}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=("windows", "macos"), required=True)
    parser.add_argument("--pip-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    report = json.loads(args.pip_report.read_text(encoding="utf-8"))
    installed = {normalized(item["metadata"]["name"]): item for item in report["install"]}
    args.output.mkdir(parents=True, exist_ok=False)
    rows = []
    requirements = [row["requirement"] for row in inventory[args.platform]]
    with (args.output / "notice-candidates.txt").open("w", encoding="utf-8") as out:
        out.write("REVIEW ONLY: original third-party notice texts; not a redistribution approval.\n")
        for requirement in requirements:
            name, version = requirement.split("==", 1)
            dist = metadata.distribution(name)
            if dist.version != version:
                raise RuntimeError(f"Version mismatch: {requirement}, found {dist.version}")
            entry = installed.get(normalized(name))
            if not entry or entry["metadata"]["version"] != version:
                raise RuntimeError(f"No matching pip installation report: {requirement}")
            download = entry["download_info"]
            url = download["url"]
            if urllib.parse.urlparse(url).hostname not in ("files.pythonhosted.org", "pypi.org"):
                raise RuntimeError(f"Unexpected wheel origin for {requirement}")
            notices = []
            for path, content, digest in notice_files(dist):
                out.write(f"\n{'=' * 72}\n{requirement} — {path}\n{'=' * 72}\n{content}\n")
                notices.append({"path": path, "sha256": digest})
            rows.append({"requirement": requirement, "wheel_url": url,
                         "wheel_hashes": download.get("archive_info", {}).get("hashes", {}),
                         "license_expression": dist.metadata.get("License-Expression"),
                         "license_field": dist.metadata.get("License"),
                         "notices": notices})
            print(f"{requirement}: {len(notices)} notice candidates")
    with ThreadPoolExecutor(max_workers=6) as pool:
        sources = list(pool.map(source_candidates, requirements))
    evidence = {"audited_commit": inventory["commit"], "audited_run": inventory["run"],
                "platform": args.platform, "distributions": rows,
                "source_candidates": sources,
                "limitations": [
                    "Versions match the audited build; earlier wheel hashes were not recorded.",
                    "Candidate notices may be incomplete, especially for native and vendored code.",
                    "PyPI sdist links are not verified corresponding source.",
                    "Python runtime, Qt native modules, wheel build scripts and native third-party licenses require separate review."
                ]}
    (args.output / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print("No notice candidates:", [row["requirement"] for row in rows if not row["notices"]])
    print("Manual source review:", [row["requirement"] for row in sources if row["status"] != "candidate"])
    print("REVIEW ONLY: no application binaries produced.")


if __name__ == "__main__":
    main()
