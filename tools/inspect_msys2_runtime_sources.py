"""Inspect the exact previously signature-verified MSYS2 source payloads.

No compilation, PKGBUILD execution, external Git config or checkout.
Archive hashes are from run 48960392704 (all four TRUST_FULLY).
"""
import hashlib
from pathlib import Path
import re
import subprocess
import tarfile

from spotdesk.dependency_archive import download_verified

BASE = "https://repo.msys2.org/mingw/sources/"
PINS = (
    ("mingw-w64-gcc-16.2.0-7", 107231432,
     "bdd1b2cd820cd67d38b42a174180bdd589b80b97af1a8b042d6c4da9176bac93",
     "fef8f693a469e0e73c56258c5d91f915145b271bc55f4fbe42a74916dc92a1d9"),
    ("mingw-w64-crt-14.0.0.r777.g38da246f8-2", 64539214,
     "21652f591b9a7230b89ff0635c86eb0c9fabb90fef31527325ccea2f357b5566",
     "6fb1cf5ee27136198238887e3530cdcd3563509b12b9339f0f34fd3e0eec0673"),
    ("mingw-w64-winpthreads-14.0.0.r777.g38da246f8-2", 64561635,
     "7d9ae822487749732b49471da08490e239f3d690ff23faf6e18fe4faa5913c7a",
     "08b07cf1d0bb8d98f91f4d6e5d1cf85977c7001cc8a402715ce0163510f0ead6"),
    ("mingw-w64-windows-default-manifest-20260815-1", 1973,
     "bed6d206e13c6ef0149f59fb7ed0a20c8665b8f39297247aded467860830f954",
     "91c02f120a4e199e014c36134737ae85e0928e6b36f28ec63c4ddc1c76336796"),
)
MINGW_COMMIT = "38da246f8b5ba7bf4a8c7f01fca63febd2de53a1"
GCC_DIGEST = "e6738e29597f733270731aa90600f37ffdc045079dfc27ec7e8192cc81085c3e"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def member(archive, name, target):
    # Extract only named data to a fixed destination; never extract paths.
    with target.open("xb") as out:
        subprocess.run(["tar", "--zstd", "-xOf", str(archive), "--", name],
                       stdout=out, check=True, timeout=180)
    if not target.stat().st_size:
        raise RuntimeError(f"Empty source member: {name}")


def notice(root, name, data, entries):
    if not 0 < len(data) <= 1024 * 1024:
        raise RuntimeError(f"Unexpected notice size: {name}")
    path = root / "runtime-notices" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    entries["notices/msys2/" + name] = path
    print("RUNTIME NOTICE", name, len(data), sha(path), flush=True)


def inspect_gcc(root, archive, entries):
    nested = root / "gcc-16.2.0.tar.xz"
    member(archive, "mingw-w64-gcc/gcc-16.2.0.tar.xz", nested)
    if sha(nested) != GCC_DIGEST:
        raise RuntimeError("Nested GCC archive differs from signed recipe")
    required = {"COPYING", "COPYING.LIB", "COPYING.RUNTIME", "COPYING3", "COPYING3.LIB"}
    found = set()
    with tarfile.open(nested, "r|xz") as source:
        for item in source:
            prefix = "gcc-16.2.0/"
            if not item.name.startswith(prefix):
                continue
            name = item.name[len(prefix):]
            if name in required and item.isfile():
                if name in found or item.size > 1024 * 1024:
                    raise RuntimeError("Unexpected GCC notice")
                with source.extractfile(item) as stream:
                    notice(root, "gcc/" + name, stream.read(), entries)
                found.add(name)
    if found != required:
        raise RuntimeError(f"Missing GCC notice files: {required - found}")
    print("PASS: nested GCC archive matches signed recipe and required license texts", flush=True)


def inspect_mingw(root, archive, names, family, entries):
    # Import the exact pack/idx pair into a fresh bare repo. Do not copy
    # package-provided configuration, refs, hooks or execute Git checkout.
    repository = root / (family + ".git")
    subprocess.run(["git", "init", "--bare", str(repository)], check=True,
                   stdout=subprocess.DEVNULL, timeout=20)
    prefix = f"mingw-w64-{family}/mingw-w64/objects/pack/"
    packs = [n for n in names if re.fullmatch(re.escape(prefix) + r"pack-[a-f0-9]{40}\.pack", n)]
    if len(packs) != 1 or packs[0][:-5] + ".idx" not in names:
        raise RuntimeError(f"Unexpected packaged Git object layout: {family}")
    for name in (packs[0], packs[0][:-5] + ".idx"):
        member(archive, name, repository / "objects/pack" / Path(name).name)
    git = ["git", "--git-dir", str(repository)]
    subprocess.run([*git, "cat-file", "-e", MINGW_COMMIT + "^{commit}"], check=True, timeout=30)
    subprocess.run([*git, "fsck", "--connectivity-only", "--no-reflogs",
                    MINGW_COMMIT], check=True, stdout=subprocess.DEVNULL, timeout=180)
    tree = subprocess.check_output([*git, "rev-parse", MINGW_COMMIT + "^{tree}"],
                                   text=True, timeout=20).strip()
    paths = ("COPYING", "COPYING.MinGW-w64-runtime/COPYING.MinGW-w64-runtime.txt",
             "COPYING.MinGW-w64/COPYING.MinGW-w64.txt",
             "mingw-w64-libraries/winpthreads/COPYING")
    for path in paths:
        data = subprocess.check_output([*git, "show", MINGW_COMMIT + ":" + path], timeout=30)
        notice(root, family + "/" + path, data, entries)
    print("PASS: packaged MinGW commit and connectivity", family, MINGW_COMMIT, tree, flush=True)
    return tree


def collect_runtime(root):
    entries = {}
    trees = []
    for name, size, digest, signature in PINS:
        filename = name + ".src.tar.zst"
        archive = root / filename
        sig = root / (filename + ".sig")
        download_verified(BASE + filename, archive, size=size, digest=digest,
                          hosts={"repo.msys2.org"})
        download_verified(BASE + sig.name, sig, size=566, digest=signature,
                          hosts={"repo.msys2.org"})
        entries["sources/msys2/" + filename] = archive
        entries["signatures/msys2/" + sig.name] = sig
        names = subprocess.check_output(["tar", "--zstd", "-tf", str(archive)],
                                        text=True, timeout=180).splitlines()
        if len(names) != len(set(names)) or len(names) > 100:
            raise RuntimeError("Unexpected source package layout")
        if name.startswith("mingw-w64-gcc-"):
            inspect_gcc(root, archive, entries)
        elif name.startswith("mingw-w64-crt-"):
            trees.append(inspect_mingw(root, archive, names, "crt", entries))
        elif name.startswith("mingw-w64-winpthreads-"):
            trees.append(inspect_mingw(root, archive, names, "winpthreads", entries))
        else:
            generator = root / "genrc.py"
            member(archive, "mingw-w64-windows-default-manifest/genrc.py", generator)
            if sha(generator) != "f2bfbcd92ab28d8671dda5a1485aae150ce5d5faf4395a6a4462cacd2a6fb60a":
                raise RuntimeError("Manifest generator differs from signed recipe")
            print("PASS: manifest generator matches signed recipe (not executed)", flush=True)
    if len(trees) != 2 or trees[0] != trees[1]:
        raise RuntimeError("CRT and winpthreads source trees differ")
    print("PASS: exact signed MSYS2 source payloads and notice candidates", flush=True)
    return entries
