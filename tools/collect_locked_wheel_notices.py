"""Review exact locked wheel notice bytes without installing or executing wheels.

Conservative build-input inventory, not the actual frozen dependency graph.
The output contains text and JSON only; no wheels, executables or release.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCKS = ("requirements-build-windows-x64.lock", "requirements-build-macos-arm64.lock")
MAX_WHEEL = 256 * 1024 * 1024
MAX_TEXT = 16 * 1024 * 1024
MAX_TOTAL_TEXT = 64 * 1024 * 1024
PREFIXES = ("license", "licence", "copying", "notice", "copyright", "authors")


def locked_inputs(root):
    rows = {}
    for filename in LOCKS:
        for line in (root / filename).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"([a-z0-9-]+)==(\S+) --hash=sha256:([a-f0-9]{64})", line)
            if not match:
                raise ValueError(f"Unreviewed lock line: {filename}: {line}")
            name, version, digest = match.groups()
            row = rows.setdefault((name, version, digest), [])
            if filename in row:
                raise ValueError(f"Duplicate locked input: {name}")
            row.append(filename)
    return rows


def approved(url, host):
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != host
            or parsed.query or parsed.fragment):
        raise ValueError(f"Unexpected download URL: {url}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Unexpected redirect")


def request(url, host):
    approved(url, host)
    opener = urllib.request.build_opener(NoRedirect())
    return opener.open(urllib.request.Request(url, headers={
        "User-Agent": "SpotDesk-wheel-notice-review/1.0"}), timeout=60)


def release(name, version):
    url = f"https://pypi.org/pypi/{urllib.parse.quote(name)}/{urllib.parse.quote(version)}/json"
    with request(url, "pypi.org") as response:
        data = response.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("Unexpected metadata size")
    return json.loads(data)["urls"]


def download(row, digest, path):
    size = row["size"]
    if not 0 < size <= MAX_WHEEL or not row["filename"].endswith(".whl"):
        raise ValueError("Unexpected wheel metadata")
    hashed = hashlib.sha256()
    count = 0
    with request(row["url"], "files.pythonhosted.org") as source, path.open("xb") as target:
        while chunk := source.read(1024 * 1024):
            count += len(chunk)
            if count > size:
                raise ValueError("Wheel exceeds expected size")
            hashed.update(chunk)
            target.write(chunk)
    if count != size or hashed.hexdigest() != digest:
        raise ValueError("Wheel identity mismatch")


def text_candidate(name):
    parts = PurePosixPath(name).parts
    lowered = tuple(p.lower() for p in parts)
    if not lowered or lowered[-1].endswith((".py", ".pyc", ".pyo", ".so", ".dll", ".pyd", ".dylib")):
        return False
    return (lowered[-1].startswith(PREFIXES)
            or ("licenses" in lowered and any(p.endswith(".dist-info") for p in lowered))
            or ("sbom" in lowered and lowered[-1].endswith((".json", ".spdx", ".xml"))))


def inspect(path, output, key):
    notices, skipped, native = [], [], []
    total = 0
    seen = set()
    with zipfile.ZipFile(path) as wheel:
        entries = wheel.infolist()
        if len(entries) > 100000:
            raise ValueError("Too many wheel entries")
        for entry in entries:
            name = entry.orig_filename.rstrip("/")
            parts = name.split("/")
            if (not name or any(p in ("", ".", "..") for p in parts)
                    or "\\" in name or ":" in name or "\x00" in name
                    or name in seen):
                raise ValueError(f"Unsafe/duplicate wheel path: {name}")
            seen.add(name)
            if entry.is_dir():
                continue
            if re.search(r"\.(?:dll|pyd|dylib|so(?:\.\d+)*)$", name, re.I):
                native.append(name)
            if not text_candidate(name):
                continue
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if mode not in (0, stat.S_IFREG) or entry.flag_bits & 1:
                raise ValueError(f"Unsafe notice member: {name}")
            if not 0 < entry.file_size <= MAX_TEXT:
                skipped.append({"path": name, "reason": "empty or exceeds text limit"})
                continue
            data = wheel.read(entry)
            try:
                if b"\x00" in data:
                    raise UnicodeError("NUL in text")
                data.decode("utf-8-sig")
            except UnicodeError:
                skipped.append({"path": name, "reason": "not UTF-8 text"})
                continue
            total += len(data)
            if total > MAX_TOTAL_TEXT:
                raise ValueError("Wheel notice text exceeds limit")
            # Never use an archive member path as a destination.
            relative = f"text/{key}/{len(notices):04d}.txt"
            target = output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
            notices.append({"path": name, "file": relative, "bytes": len(data),
                            "sha256": hashlib.sha256(data).hexdigest()})
    return {"notices": notices, "skipped": skipped, "native_candidates": sorted(native)}


def main():
    output = ROOT / "wheel-notice-evidence"
    output.mkdir(exist_ok=False)
    rows = locked_inputs(ROOT)
    report = []
    cache = {}
    for (name, version, digest), locks in sorted(rows.items()):
        if (name, version) not in cache:
            cache[name, version] = release(name, version)
        urls = cache[name, version]
        matches = [r for r in urls if r["packagetype"] == "bdist_wheel"
                   and r["digests"]["sha256"] == digest]
        if len(matches) != 1:
            raise ValueError(f"Expected one exact wheel: {name} {version} {digest}")
        wheel = matches[0]
        with tempfile.TemporaryDirectory(prefix="spotdesk-wheel-notices-") as directory:
            path = Path(directory) / "input.whl"
            download(wheel, digest, path)
            key = name + "-" + digest
            result = inspect(path, output, key)
        sources = [{"filename": r["filename"], "url": r["url"],
                    "sha256": r["digests"]["sha256"], "yanked": r["yanked"]}
                   for r in urls if r["packagetype"] == "sdist"]
        row = {"name": name, "version": version, "sha256": digest,
               "filename": wheel["filename"], "url": wheel["url"],
               "bytes": wheel["size"], "locks": locks, "source_candidates": sources,
               **result}
        report.append(row)
        print("WHEEL NOTICE", name, version, digest, len(result["notices"]),
              "skipped", len(result["skipped"]), "native", len(result["native_candidates"]), flush=True)
    (output / "manifest.json").write_text(json.dumps({
        "scope": "exact locked build inputs; review only, not a frozen SBOM or license clearance",
        "locks": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in LOCKS},
        "wheels": report,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("NOTICE TOTAL", len(report), sum(len(r["notices"]) for r in report),
          "no text candidates", [(r["name"], r["version"]) for r in report if not r["notices"]],
          "skipped", sum(len(r["skipped"]) for r in report), flush=True)


if __name__ == "__main__":
    main()
