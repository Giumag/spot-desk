"""Stage a Windows diagnostic payload requiring the central MSVC runtime.

The exact excluded files were inspected in run 48795969781. No system
files or installed wheels are touched. This is not a release approval.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat


EXCLUDED = {
    "_internal/vcruntime140_1.dll": "a7146c08f89fe5b04541ab507cdb59ff7b44534d4ba3c668a426c6450a03434e",
    "_internal/vcruntime140.dll": "d1f4225df2cd877dbf130d5668a021dce3f94118455ff5ec952061c30afc9ce7",
    "_internal/pyside6/msvcp140_1.dll": "bda93874952535bd1e6a0d681f0858a1876c5eccd5734b0b3ad6558a0009e682",
    "_internal/pyside6/msvcp140_2.dll": "ce032ef5f4b479dce9ec5535660957b77ddd17087038c8074a2cce376ca34334",
    "_internal/pyside6/msvcp140.dll": "2869f84e6de14c91502fddde24b2e5922bffa7fc5bcf15148f062bd689c5bc78",
    "_internal/pyside6/vcruntime140_1.dll": "8340fe33fa8de1a3173676bdaec686746affb8e6082d3b7201b2dc7492c0d552",
    "_internal/pyside6/vcruntime140.dll": "656637d48fd0a54d07dbde30db0a0c95fd78b6f5f14f152608e98fc437d5b4bf",
    "_internal/shiboken6/msvcp140.dll": "2fb24e1c0f24b4f151a9b1675438050f5c7e5e7c136d00405b49e94f1deead8a",
    "_internal/shiboken6/vcruntime140_1.dll": "55261fe7c673bcbe4e0623f798bac4e45f2187f44387a8c2bf3208a3402e99e6",
    "_internal/shiboken6/vcruntime140.dll": "4e58698afb96bdb81a954f55861238577331da333c0bcfdbb0b8b5d5bd722f7b",
}
RUNTIME_NAME = re.compile(r"(?:msvcp|msvcr|vcruntime|concrt|vcomp|vcamp)1[0-9]{2}.*\.dll$|ucrtbase.*\.dll$|api-ms-win-crt-.*\.dll$", re.I)


def _check_path(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError(f"Redirected bundle path: {path}")
    return info


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _raise(error):
    raise error


def inventory(root):
    """Return case-insensitive keys, original paths and file hashes."""
    if not stat.S_ISDIR(_check_path(root).st_mode):
        raise ValueError("Bundle must be a directory")
    entries = {}
    for parent, directories, files in os.walk(root, followlinks=False, onerror=_raise):
        for name in sorted(directories + files):
            path = Path(parent) / name
            info = _check_path(path)
            relative = path.relative_to(root).as_posix()
            key = relative.casefold()
            if key in entries:
                raise ValueError(f"Case-insensitive bundle collision: {relative}")
            if stat.S_ISDIR(info.st_mode):
                entries[key] = (relative, None)
            elif stat.S_ISREG(info.st_mode):
                entries[key] = (relative, _digest(path))
            else:
                raise ValueError(f"Unsupported bundle entry: {relative}")
    return entries


def stage(source, destination, expected=EXCLUDED):
    source, destination = Path(source).absolute(), Path(destination).absolute()
    _check_path(source)
    source = source.resolve(strict=True)
    if os.path.lexists(destination):
        raise FileExistsError(destination)
    parent = destination.parent.resolve(strict=True)
    destination = parent / destination.name
    if destination == source or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("Source and destination must be separate")
    before = inventory(source)
    if "spotdeskprobe.exe" not in before or before["spotdeskprobe.exe"][1] is None:
        raise ValueError("Not a SpotDesk diagnostic payload")
    actual = {key: digest for key, (relative, digest) in before.items()
              if digest is not None and RUNTIME_NAME.fullmatch(Path(relative).name)}
    if actual != expected:
        missing = sorted(expected.keys() - actual.keys())
        extra = sorted(actual.keys() - expected.keys())
        changed = sorted(key for key in actual.keys() & expected.keys() if actual[key] != expected[key])
        raise ValueError(f"MSVC inventory mismatch: missing={missing}, extra={extra}, changed={changed}")

    def exclude(directory, names):
        base = Path(directory).relative_to(source)
        return [name for name in names if (base / name).as_posix().casefold() in expected]

    # Copy only to a newly created staging directory. Never modify the input.
    shutil.copytree(source, destination, ignore=exclude)
    after = inventory(destination)
    if after != {key: item for key, item in before.items() if key not in expected}:
        raise RuntimeError("Staged payload differs beyond the reviewed exclusions")
    if inventory(source) != before:
        raise RuntimeError("Input bundle changed during staging")
    print(f"PASS: omitted {len(expected)} exact private runtime DLLs; retained {len(after)} unchanged entries.")
    return after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Native staging is Windows-only")
    stage(args.source, args.destination)


if __name__ == "__main__":
    main()
