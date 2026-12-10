"""Check availability and integrity of source candidates, not license clearance."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tarfile
import tempfile
from urllib.parse import urlparse
from urllib.request import urlopen
import zipfile


QT = "https://download.qt.io/official_releases/qt/6.12/6.12.1/submodules/"
PYSIDE = "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/"
NATIVE = [
    ("Python-3.13.17.tar.xz", "https://www.python.org/ftp/python/3.13.17/",
     "6020bd10aff3bf4821be16f088ebb1591beb7b811dcd8fab1da8f7c22a7b27e7"),
    ("pyside-setup-everywhere-src-6.12.1.tar.xz", PYSIDE,
     "0aa1cc6fccad1a3d326c01a793597d2c7cc9c81a9da2c2dd37e5d0bab04f2300"),
    ("qtbase-everywhere-src-6.12.1.tar.xz", QT,
     "cd837bb9fd631e20439a04eaa0c2f252f19ad92fdf5adf10229d0fbc2fab2d53"),
    ("qtsvg-everywhere-src-6.12.1.tar.xz", QT,
     "6a7157a9a0556a129ae6582c7fbe57a0d6c0b83083cfcbd38d5d4a93b30c46e1"),
    ("qtimageformats-everywhere-src-6.12.1.tar.xz", QT,
     "20a40732228cf0734c5b2335d4a816c1cab97dcdcc6d13073c0b1065e1c6c608"),
]
HOSTS = {"files.pythonhosted.org", "download.qt.io", "www.python.org"}
MAX_BYTES = 160 * 1024 * 1024


def check(item):
    result = dict(item)
    try:
        url = urlparse(item["url"])
        if url.scheme != "https" or url.hostname not in HOSTS:
            raise ValueError("Unexpected source origin")
        expected = item["sha256"]
        if not re.fullmatch(r"[a-f0-9]{64}", expected):
            raise ValueError("Invalid expected SHA-256")
        digest = hashlib.sha256()
        size = 0
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "source"
            with urlopen(item["url"], timeout=45) as response, archive.open("wb") as out:
                if urlparse(response.geturl()).scheme != "https":
                    raise ValueError("Source redirect is not HTTPS")
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise ValueError("Source exceeds diagnostic size limit")
                    digest.update(chunk)
                    out.write(chunk)
            if digest.hexdigest() != expected:
                raise ValueError("SHA-256 mismatch")
            notices = {}
            def capture(name, data):
                parts = PurePosixPath(name).parts
                if len(parts) < 2:
                    return
                if len(parts) == 2 and parts[-1].lower().startswith(("license", "copying", "notice")) or len(parts) == 3 and parts[-2] == "LICENSES":
                    if len(data) <= 250_000:
                        try:
                            notices[name] = data.decode("utf-8-sig")
                        except UnicodeDecodeError:
                            pass
            if zipfile.is_zipfile(archive):
                with zipfile.ZipFile(archive) as source:
                    names = source.namelist()
                    if item.get("native"):
                        for entry in source.infolist():
                            if not entry.is_dir() and entry.file_size <= 250_000:
                                parts = PurePosixPath(entry.filename).parts
                                if len(parts) <= 3:
                                    capture(entry.filename, source.read(entry))
            else:
                with tarfile.open(archive, "r:*") as source:
                    names = []
                    for entry in source:
                        if not entry.isfile():
                            continue
                        names.append(entry.name)
                        if item.get("native") and entry.size <= 250_000 and len(PurePosixPath(entry.name).parts) <= 3:
                            stream = source.extractfile(entry)
                            if stream:
                                capture(entry.name, stream.read())
            if not names:
                raise ValueError("Empty source archive")
            result.update(status="verified archive", bytes=size, entries=len(names),
                          native_notice_candidates=notices)
    except Exception as exc:
        result.update(status="failed", error=f"{type(exc).__name__}: {exc}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    if evidence["platform"] != "windows" or evidence["audited_run"] != 48576743970:
        raise ValueError("Unexpected audited evidence")
    expected = {"PySide6_Essentials==6.12.1", "shiboken6==6.12.1"}
    missing = {row["requirement"] for row in evidence["source_candidates"] if not row.get("sdists")}
    if missing != expected or len(evidence["distributions"]) != 67:
        raise ValueError("Unexpected source candidate set")
    items = [dict(sdist, requirement=row["requirement"]) for row in evidence["source_candidates"]
             for sdist in row.get("sdists", []) if not sdist.get("yanked")]
    if len({item["requirement"] for item in items}) != 65:
        raise ValueError("Incomplete source candidate set")
    items += [{"filename": name, "url": base + name, "sha256": digest, "native": True}
              for name, base, digest in NATIVE]
    args.output.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(check, items))
    with (args.output / "native-notice-candidates.txt").open("w", encoding="utf-8") as out:
        out.write("REVIEW ONLY: source archive notice candidates; not complete distribution notices.\n")
        for row in results:
            for path, content in row.pop("native_notice_candidates", {}).items():
                out.write(f"\n{row['filename']} — {path}\n{content}\n")
    (args.output / "source-availability.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for row in results:
        print(row["filename"], row["status"], row.get("bytes", row.get("error", "")), flush=True)
    failed = [row["filename"] for row in results if row["status"] != "verified archive"]
    print(f"Verified {len(results) - len(failed)}/{len(results)} archives. Failed: {failed}")
    print("Archive availability is not proof of corresponding source or redistribution clearance.")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
