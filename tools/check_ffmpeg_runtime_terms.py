"""Inspect selected GCC source and manifest terms, without building code."""
import hashlib
from pathlib import Path
import subprocess
import tarfile
import tempfile

from tools.inspect_msys2_runtime_sources import (
    BASE, PINS, GCC_DIGEST, member, sha, download_verified,
)

GCC_FILES = {
    "libgcc/libgcc2.c": "2d4434c6fd5ad92878fe8de550fc6ff2d4a11d1c",
    "libgcc/config/i386/cygwin.S": "d96578bdc45de270be6c894802a68fd7a5127721",
    "libgcc/config/i386/cpuinfo.c": "1af0cfb3eefe265b9d6df30c4d909779b72936f6",
    "libgcc/config/i386/cygming-crtbegin.c": "8435a125817fc6e174cde70bc7d99d373e0c6e93",
    "libgcc/config/i386/cygming-crtend.c": "3dfae1eb7e425f45327907d8035e8f43d006eafb",
}


def fetch(root, pin):
    name, size, digest, _ = pin
    archive = root / (name + ".src.tar.zst")
    download_verified(BASE + archive.name, archive, size=size, digest=digest,
                      hosts={"repo.msys2.org"})
    return archive


def check_gcc(root, archive):
    nested = root / "gcc-16.2.0.tar.xz"
    member(archive, "mingw-w64-gcc/gcc-16.2.0.tar.xz", nested)
    if sha(nested) != GCC_DIGEST:
        raise RuntimeError("Nested archive differs from signed recipe")
    found = set()
    with tarfile.open(nested, "r|xz") as source:
        for item in source:
            prefix = "gcc-16.2.0/"
            if not item.name.startswith(prefix):
                continue
            name = item.name[len(prefix):]
            if name not in GCC_FILES:
                continue
            if name in found or not item.isfile() or not 0 < item.size <= 1024 * 1024:
                raise RuntimeError(f"Unexpected source entry: {name}")
            with source.extractfile(item) as stream:
                data = stream.read()
            blob = hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()
            print("GCC SOURCE", name, blob, hashlib.sha256(data).hexdigest(), flush=True)
            if blob != GCC_FILES[name]:
                raise RuntimeError(f"Upstream tag comparison failed: {name}")
            if b"GCC Runtime Library Exception" not in data:
                raise RuntimeError(f"Runtime exception wording absent: {name}")
            found.add(name)
    if found != set(GCC_FILES):
        raise RuntimeError(f"Missing sources: {set(GCC_FILES) - found}")
    print("PASS: five signed-package primary sources match reviewed upstream blobs", flush=True)

    names = subprocess.check_output(["tar", "--zstd", "-tf", str(archive)],
                                    text=True, timeout=180).splitlines()
    patches = sorted(n for n in names if n.endswith(".patch"))
    if not patches or len(patches) > 100 or len(patches) != len(set(patches)):
        raise RuntimeError("Unexpected patch inventory")
    for name in patches:
        target = root / "patch-review.txt"
        member(archive, name, target)
        if target.stat().st_size > 16 * 1024 * 1024:
            raise RuntimeError("Unexpected patch size")
        print("PATCH", name, sha(target), flush=True)
        for line in target.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith(("diff --git ", "--- ", "+++ ")):
                print(repr(line[:500]), flush=True)
        target.unlink()
    print("Patch targets are evidence for manual review, not a clearance.", flush=True)


def check_manifest(root, archive):
    generator = root / "genrc.py"
    member(archive, "mingw-w64-windows-default-manifest/genrc.py", generator)
    if sha(generator) != "f2bfbcd92ab28d8671dda5a1485aae150ce5d5faf4395a6a4462cacd2a6fb60a":
        raise RuntimeError("Manifest generator differs from signed recipe")
    print("MANIFEST GENERATOR (read only)", sha(generator), flush=True)
    for line in generator.read_text(encoding="utf-8").splitlines():
        print(repr(line), flush=True)
    print("PASS: exact generator read, not executed; review terms manually.", flush=True)


def main():
    with tempfile.TemporaryDirectory(prefix="spotdesk-runtime-terms-") as directory:
        root = Path(directory)
        check_gcc(root, fetch(root, PINS[0]))
        check_manifest(root, fetch(root, PINS[-1]))


if __name__ == "__main__":
    main()
