"""Review-only OSV query for exact Python build inputs (no packages installed)."""
import json
from pathlib import Path
import re
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
API = "https://api.osv.dev/v1/querybatch"


def main():
    inputs = {}
    for lock in sorted(ROOT.glob("requirements-build-*.lock")):
        for line in lock.read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"([a-z0-9-]+)==([^ ]+) --hash=sha256:[a-f0-9]{64}", line)
            if not match:
                raise ValueError(f"Unexpected lock syntax: {lock.name}")
            inputs.setdefault(match.groups(), set()).add(lock.name)
    if not inputs:
        raise ValueError("No build inputs")
    pairs = sorted(inputs)
    query = {"queries": [{"package": {"ecosystem": "PyPI", "name": name},
                         "version": version} for name, version in pairs]}
    request = urllib.request.Request(API, data=json.dumps(query).encode("utf-8"),
                                    headers={"Content-Type": "application/json",
                                             "User-Agent": "SpotDesk-review"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("Oversized OSV result")
    results = json.loads(data)["results"]
    if len(results) != len(pairs):
        raise ValueError("Incomplete OSV response")
    found = []
    for (name, version), result in zip(pairs, results, strict=True):
        if result.get("next_page_token"):
            raise ValueError("Paginated result requires further review")
        ids = sorted({item["id"] for item in result.get("vulns", [])})
        if ids:
            found.append({"name": name, "version": version, "ids": ids,
                          "locks": sorted(inputs[(name, version)])})
            print("REVIEW", name, version, ", ".join(ids), flush=True)
    print("Queried exact PyPI versions:", len(pairs), flush=True)
    print("Packages with reported advisories:", len(found), flush=True)
    print(json.dumps(found, indent=2), flush=True)
    print("REVIEW ONLY: OSV coverage is incomplete; includes build-only inputs and"
          " does not cover statically bundled native libraries, FFmpeg or Deno.", flush=True)


if __name__ == "__main__":
    main()
