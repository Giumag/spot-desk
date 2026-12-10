"""Retrieve the installed Pillow and Qt wheel SBOMs, not an app inventory.

Evidence only: missing SBOMs and vulnerable components remain release blockers.
No app binaries, wheel binaries or credentials are copied.
"""
from importlib import metadata
from pathlib import Path
import json
import shutil

from PIL import features

OUT = Path("native-wheel-evidence")
TARGETS = ("pillow", "PySide6-Essentials", "shiboken6")


def main():
    OUT.mkdir(exist_ok=False)
    rows = []
    for name in TARGETS:
        dist = metadata.distribution(name)
        files = []
        sboms = []
        for entry in dist.files or []:
            if entry.is_absolute() or ".." in entry.parts:
                continue
            path = str(entry).replace("\\", "/")
            lower = path.lower()
            if "brotli" in lower or "freetype" in lower:
                files.append(path)
            is_sbom = any(token in lower for token in ("sbom", "spdx", "cyclonedx"))
            if not is_sbom or not lower.endswith((".json", ".spdx", ".xml", ".cdx", ".txt")):
                continue
            source = Path(dist.locate_file(entry))
            if not source.is_file() or source.stat().st_size > 30_000_000:
                continue
            dest = OUT / name / Path(path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
            sboms.append(path)
        row = {"name": name, "version": dist.version, "sboms": sorted(sboms),
               "brotli_or_freetype_paths": sorted(files)}
        rows.append(row)
        print(json.dumps(row), flush=True)
    versions = {name: features.version(name) for name in features.get_supported()}
    print("Pillow features:", json.dumps(versions), flush=True)
    (OUT / "summary.json").write_text(json.dumps({"distributions": rows,
        "pillow_features": versions}, indent=2) + "\n", encoding="utf-8")
    print("EVIDENCE ONLY: this does not establish a safe or redistributable bundle.")


if __name__ == "__main__":
    main()
