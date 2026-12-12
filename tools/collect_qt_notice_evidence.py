"""Collect Qt attribution texts from the exact source referenced by prior SPDX evidence.

Review only. Does not execute upstream code or build Qt.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import posixpath
import re
import subprocess
import tempfile

COMMITS = {
    "qtbase": "5af1a37e31a869cd6eb8a73d82e2c71a450e6634",
    "qtsvg": "ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00",
}
DOCUMENTS = {
    "windows": {
        "qtbase-8c005e709e0bdb92e1bb0f0d78c1859853b1a342.spdx": "bdf74711244d6a6771e5971952caabee9b16a62d066b7493545e977cf1982474",
        "qtsvg-3592234ab66664c49b22a4747e745bea7dbb2a1f.spdx": "712c9e44a4974a843e3458538943d9cc21e9bc8d0bd7b355f9e4e9d721b1463a",
    },
    "macos": {
        "qtbase-65290f9dfa9c6970efb2a47e7ee84d54615d499b.spdx": "6be4de3c2f27ec8837bb9195353a8c12f264d51a6a261449a96e67bcf31f0e73",
        "qtsvg-5656724a4de17501735c7385759721435edc57f6.spdx": "d1eb6efbc0b28f34fe1288170aa694d8ae217aa0a07a96f5f8bc3b0d0183e2d5",
    },
}
COMMON = {
    "Core", "Gui", "Network", "Svg", "Widgets", "QSvgIconPlugin",
    "QSvgPlugin", "QICOPlugin", "QJpegPlugin", "QGifPlugin", "QTuioTouchPlugin",
    "QMinimalIntegrationPlugin", "QOffscreenIntegrationPlugin",
    "QTlsBackendOpenSSLPlugin", "QTlsBackendCertOnlyPlugin",
}
ROOTS = {
    "windows": COMMON | {"QWindowsIntegrationPlugin", "QWindowsDirect2DIntegrationPlugin",
                         "QModernWindowsStylePlugin", "QNLMNIPlugin", "QSchannelBackendPlugin"},
    "macos": COMMON | {"DBus", "QCocoaIntegrationPlugin", "QMacStylePlugin",
                       "QAppleNetworkInformationPlugin", "QSecureTransportBackendPlugin"},
}
COUNTS = {"windows": (73, 47), "macos": (77, 45)}
MAX_TEXT = 2 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def scope(target, directory):
    packages = {}
    edges = collections.defaultdict(set)
    for name, expected in DOCUMENTS[target].items():
        data = (directory / name).read_bytes()
        if digest(data) != expected:
            raise ValueError(f"Unexpected SPDX identity: {name}")
        content = data.decode("utf-8").replace("\r\n", "\n")
        for record in re.split(r"^PackageName: ", content, flags=re.M)[1:]:
            pkg_name = record.splitlines()[0]
            pkg_id = re.search(r"^SPDXID: (.*)$", record, re.M)[1]
            if pkg_id in packages:
                raise ValueError("Duplicate SPDX package ID")
            packages[pkg_id] = (pkg_name, record)
        for line in re.findall(r"^Relationship: (.*)$", content, re.M):
            parent, relationship, child = line.split()[:3]
            if relationship == "DEPENDS_ON":
                edges[parent].add(child.split(":")[-1])
    todo = [key for key, (name, _) in packages.items() if name in ROOTS[target]]
    if len(todo) != 20 or {packages[key][0] for key in todo} != ROOTS[target]:
        raise ValueError("Changed Qt root inventory")
    seen = set()
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        todo.extend(child for child in edges[key] if child in packages)
    rows, other = [], []
    for key in sorted(seen, key=lambda key: packages[key][0]):
        name, record = packages[key]
        match = re.search(r"Information extracted from:\s+[^\n]*?/(qtbase|qtsvg)/([^\n]+)"
                          r"\s+Entry index: (\d+)\s+Id: (.*)", record)
        if match:
            module, path, index, identifier = match.groups()
            rows.append({"package": name, "module": module, "path": path,
                         "index": int(index), "id": identifier})
        else:
            other.append(name)
    if (len(seen), len(rows)) != COUNTS[target]:
        raise ValueError("Changed Qt dependency closure")
    return rows, other


def source_path(parent, name):
    if not isinstance(name, str) or not name or name.startswith("/") or "\\" in name:
        raise ValueError("Invalid source license path")
    path = posixpath.normpath(posixpath.join(parent, name))
    if path == ".." or path.startswith("../") or path.startswith("/"):
        raise ValueError("Source license outside repository")
    return path


def git(repo, *args):
    return subprocess.check_output(["git", "--git-dir", str(repo), "--no-replace-objects", *args],
                                   timeout=180, stderr=subprocess.PIPE)


def fetch_tree(root, module, commit):
    repo = root / (module + ".git")
    subprocess.run(["git", "init", "--bare", str(repo)], check=True, timeout=30)
    git(repo, "-c", "protocol.file.allow=never", "fetch", "--depth=1", "--no-tags",
        f"https://github.com/qt/{module}.git", commit)
    if git(repo, "rev-parse", "FETCH_HEAD").decode().strip() != commit:
        raise ValueError(f"Unexpected source commit: {module}")
    return repo


def collect(inputs, output):
    scopes = {target: scope(target, directory) for target, directory in inputs.items()}
    output.mkdir(exist_ok=False)
    files = {}
    reports = {}
    with tempfile.TemporaryDirectory(prefix="spotdesk-qt-source-") as work:
        repos = {m: fetch_tree(Path(work), m, c) for m, c in COMMITS.items()}

        def read(module, path):
            key = module + "/" + path
            if key not in files:
                repo, commit = repos[module], COMMITS[module]
                object_id = git(repo, "rev-parse", commit + ":" + path).decode().strip()
                if not re.fullmatch(r"[a-f0-9]{40}", object_id):
                    raise ValueError("Unexpected Git blob ID")
                if git(repo, "cat-file", "-t", object_id).strip() != b"blob":
                    raise ValueError("Source license not a blob")
                size = int(git(repo, "cat-file", "-s", object_id))
                if not 0 < size <= MAX_TEXT:
                    raise ValueError("Unexpected source text size")
                data = git(repo, "cat-file", "blob", object_id)
                if len(data) != size or b"\x00" in data:
                    raise ValueError("Unexpected source text")
                data.decode("utf-8-sig")
                dest = output / "text" / module / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as stream:
                    stream.write(data)
                files[key] = {"blob": object_id, "sha256": digest(data), "bytes": size}
            return (output / "text" / key).read_bytes()

        for target, (rows, other) in scopes.items():
            selected = []
            for row in rows:
                module, path = row["module"], row["path"]
                data = read(module, path)
                # Qt's attribution JSON can contain literal line breaks in
                # strings. Retain the original bytes; tolerate them only for parsing.
                records = json.loads(data.decode("utf-8-sig"), strict=False)
                records = records if isinstance(records, list) else [records]
                record = records[row["index"]]
                if record["Id"] != row["id"]:
                    raise ValueError(f"SPDX/source attribution mismatch: {row}")
                license_id = record["LicenseId"]
                names = record.get("LicenseFiles", [])
                if isinstance(names, str):
                    names = [names]
                if record.get("LicenseFile"):
                    names = [*names, record["LicenseFile"]]
                paths = [source_path(posixpath.dirname(path), name) for name in names]
                if not paths:
                    # Qt's REUSE texts are the source fallback for entries without
                    # explicit license files. Keep source record copyrights too.
                    ids = [part for part in re.findall(r"[A-Za-z0-9][A-Za-z0-9.+-]*", license_id)
                           if part not in ("AND", "OR", "WITH")]
                    paths = ["LICENSES/" + item + ".txt" for item in ids]
                found, missing = [], []
                for item in dict.fromkeys(paths):
                    try:
                        read(module, item)
                        found.append(module + "/" + item)
                    except subprocess.CalledProcessError:
                        missing.append(item)
                selected.append({**row, "license": license_id,
                                 "copyright": record.get("Copyright"), "texts": found,
                                 "unresolved_texts": missing})
            reports[target] = {"roots": sorted(ROOTS[target]), "attributions": selected,
                               "other_packages": other}
            print("QT ATTRIBUTIONS", target, len(selected), "unresolved",
                  [(r["id"], r["unresolved_texts"]) for r in selected if r["unresolved_texts"]],
                  flush=True)
        # Select the FreeType License for GPLv3 combined distribution and retain
        # its explicit attribution text, not GPLv2-only as the selected option.
        read("qtbase", "src/3rdparty/freetype/docs/FTL.TXT")
    manifest = {"scope": "exact source attribution candidates from prior Qt SPDX closure; not a linked SBOM",
                "source_commits": COMMITS, "spdx_sha256": DOCUMENTS, "targets": reports,
                "files": files, "open": ["review unresolved texts and per-file terms",
                                          "actual Qt binding and final corresponding sources",
                                          "physical acceptance of Windows without Mesa"]}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("QT SOURCE NOTICE FILES", len(files), "manifest SHA256",
          digest((output / "manifest.json").read_bytes()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("windows", type=Path)
    parser.add_argument("macos", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect({"windows": args.windows, "macos": args.macos}, args.output)
