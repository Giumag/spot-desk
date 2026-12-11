"""Report actual frozen modules and collected files for license review.

This is evidence for manual review, not a license compliance certificate.
The TOC format and archive reader are tied to the pinned PyInstaller version.
No binary or source archive is published by this tool.
"""
import ast
import os
from collections import Counter, defaultdict
from importlib import metadata
from pathlib import Path
import platform
import sys

from PyInstaller.archive.readers import CArchiveReader


def main():
    root = Path(__file__).resolve().parents[1]
    work = root / "build" / "SpotDeskProbe"
    bundle = root / "dist" / "SpotDeskProbe"
    binary = bundle / ("SpotDeskProbe.exe" if sys.platform == "win32" else "SpotDeskProbe")
    archive = CArchiveReader(str(binary))
    pyz_names = [name for name, entry in archive.toc.items() if entry[-1] == "z"]
    if len(pyz_names) != 1:
        raise RuntimeError(f"Unexpected embedded PYZ archives: {pyz_names}")
    pyz = archive.open_embedded_archive(pyz_names[0])
    if any(name == "tools" or name.startswith(("tools.", "tests.")) or name == "PIL._imagingft" for name in pyz.toc):
        raise RuntimeError("Unexpected diagnostic fixture or excluded module in application")
    print("Application archive excludes diagnostic fixtures and optional Pillow font extension.")
    _, pure = ast.literal_eval((work / "PYZ-00.toc").read_text(encoding="utf-8"))
    (collected,) = ast.literal_eval((work / "COLLECT-00.toc").read_text(encoding="utf-8"))

    distributions = {}
    owners = defaultdict(set)
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        distributions[name] = dist
        for file in dist.files or []:
            owners[Path(dist.locate_file(file)).resolve()].add(name)

    counts = defaultdict(Counter)
    unresolved = []
    missing = []

    def record(kind, name, source):
        matches = owners.get(Path(source).resolve(), set()) if source not in (None, "-") else set()
        if len(matches) == 1:
            counts[next(iter(matches))][kind] += 1
        else:
            unresolved.append((kind, name, str(source), ", ".join(sorted(matches))))

    pure_sources = {name: source for name, source, _ in pure}
    for name in sorted(pyz.toc):
        record("PYZ", name, pure_sources.get(name))

    for name, source, kind in collected:
        path = bundle / (name if kind == "EXECUTABLE" else str(Path("_internal") / name))
        if not (path.exists() or path.is_symlink()):
            missing.append((kind, name))
            continue
        if kind == "SYMLINK":
            continue
        record(kind, name, source)

    print("BUNDLE AUDIT:", platform.platform(), platform.machine(), sys.version.split()[0])
    print("PyInstaller:", metadata.version("pyinstaller"))
    print("PYZ module count:", len(pyz.toc))
    print("Embedded executable entries (separate review):")
    for name, entry in sorted(archive.toc.items()):
        if name != pyz_names[0]:
            print(" ", entry[-1], name)
    print("Matched installed distributions (file attribution, not legal determination):")
    for name in sorted(counts, key=str.casefold):
        dist = distributions[name]
        meta = dist.metadata
        declared = meta.get("License-Expression") or meta.get("License") or ""
        if "\n" in declared or len(declared) > 160:
            declared = "(long License field; inspect installed metadata)"
        classifiers = [c for c in meta.get_all("Classifier", []) if c.startswith("License ::")]
        print(f"  {name}=={dist.version} | {dict(counts[name])} | {declared or 'NOT DECLARED'} | {classifiers}")
        license_files = []
        for file in dist.files or []:
            parts = [part.lower() for part in file.parts]
            if ("licenses" in parts or parts[-1].startswith(("license", "copying", "notice", "copyright"))):
                license_files.append(str(file))
        print("    Candidate notice/license files:", "; ".join(sorted(license_files)) or "NONE FOUND")
    print("Installed distributions without a unique matched file (not necessarily absent):")
    print("  " + ", ".join(f"{n}=={distributions[n].version}" for n in sorted(distributions.keys() - counts.keys())))
    print("Unresolved file ownership (includes Python stdlib, bootloader, application, native libraries and namespaces):")
    for kind, name, source, matches in unresolved:
        print(f"  {kind} | {name} | {source} | {matches or 'UNMATCHED'}")
    print("TOC entries not found in output (review required):", missing)
    print("Physical bundle files and symlinks:")
    for path in sorted(bundle.rglob("*")):
        if path.is_symlink():
            print("  LINK", path.relative_to(bundle), "->", path.readlink())
        elif path.is_file():
            print(" ", path.relative_to(bundle), path.stat().st_size)
    # Unexpected native files from unrelated installed software are a build
    # failure, even though allowed roots still require license review.
    if sys.platform == "win32":
        native_rapidfuzz = [p.relative_to(bundle) for p in bundle.rglob("*")
                            if p.is_file() and p.suffix.lower() in (".pyd", ".dll")
                            and ("rapidfuzz" in str(p.relative_to(bundle)).lower()
                                 or p.name.lower().startswith("msvcp140-a4c2229bdc2a2a630acdc095b4d86008"))]
        if native_rapidfuzz or any(counts[n][kind] for n in counts if n.casefold() == "rapidfuzz"
                                  for kind in ("BINARY", "EXTENSION")):
            raise RuntimeError(f"Unexpected native RapidFuzz files: {native_rapidfuzz}")
        print("PASS: RapidFuzz native extensions and renamed MSVC DLL absent.")
        roots = [Path(sys.base_prefix).resolve(),
                 (Path(os.environ["SystemRoot"]) / "System32").resolve()]
        foreign = [(name, source) for kind, name, source, _ in unresolved
                   if kind in ("BINARY", "EXTENSION")
                   and not any(Path(source).resolve().is_relative_to(p) for p in roots)]
        print("Unattributed Windows native files outside approved roots:", foreign)
        if foreign:
            raise RuntimeError("Unexpected native library provenance")
    if missing:
        raise RuntimeError("Missing collected bundle entries")
    print("AUDIT ONLY: no redistribution approval; review all embedded, unresolved and native entries.")
    for name in ("spotdl", "mutagen", "PySide6_Essentials", "yt-dlp"):
        normalized = name.lower().replace("_", "-")
        if not any(n.lower().replace("_", "-") == normalized for n in counts):
            raise RuntimeError(f"Expected bundled distribution not attributed: {name}")


if __name__ == "__main__":
    main()
