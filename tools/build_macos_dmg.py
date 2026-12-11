"""Build the gated native ARM64 DMG candidate; not a release."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import tempfile


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Bundle must be a real directory")
    root = root.resolve(strict=True)
    entries = {}

    def fail(error):
        raise error

    for directory, dirs, files in os.walk(root, followlinks=False, onerror=fail):
        for name in dirs + files:
            path = Path(directory) / name
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                target = os.readlink(path)
                if Path(target).is_absolute() or not path.resolve(strict=True).is_relative_to(root):
                    raise ValueError(f"External bundle link: {path}")
                value = ("link", target)
            elif stat.S_ISREG(mode):
                value = ("file", digest(path), mode & 0o111)
            elif stat.S_ISDIR(mode):
                value = ("directory",)
            else:
                raise RuntimeError(f"Unexpected bundle entry: {path}")
            entries[path.relative_to(root)] = value
    return entries


def command(*args, timeout=180, **kwargs):
    return subprocess.run(args, check=True, timeout=timeout, **kwargs)


def build_candidate(source, output):
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("Native macOS ARM64 required")
    source, output = Path(source).absolute(), Path(output).absolute()
    if source.name != "SpotDeskProbe.app" or source.is_symlink() or not source.is_dir():
        raise ValueError("Expected the frozen SpotDeskProbe.app directory")
    source = source.resolve(strict=True)
    output = output.parent.resolve(strict=True) / output.name
    if output.suffix.lower() != ".dmg" or output.is_relative_to(source):
        raise ValueError("Output must be a separate DMG path")
    if os.path.lexists(output):
        raise FileExistsError(output)
    expected = inventory(source)
    if not expected:
        raise RuntimeError("Empty source application")
    command("/usr/bin/codesign", "--verify", "--deep", "--strict", str(source))
    with tempfile.TemporaryDirectory(prefix="spotdesk-dmg-build-") as directory:
        work = Path(directory)
        staging = work / "staging"
        staging.mkdir()
        command("/usr/bin/ditto", str(source), str(staging / source.name))
        if inventory(staging / source.name) != expected:
            raise RuntimeError("Staged app differs from original")
        (staging / "Applications").symlink_to("/Applications")
        image = work / "SpotDesk-Candidate.dmg"
        command("/usr/bin/hdiutil", "create", "-volname", "SpotDesk",
                "-srcfolder", str(staging), "-fs", "HFS+", "-format", "UDZO", str(image))
        command("/usr/bin/hdiutil", "verify", str(image))
        if inventory(source) != expected:
            raise RuntimeError("Source app changed during packaging")
        with output.open("xb") as target, image.open("rb") as stream:
            shutil.copyfileobj(stream, target)
        if digest(output) != digest(image):
            raise RuntimeError("Copied disk image differs")
    print("Candidate DMG:", output.stat().st_size, "SHA256:", digest(output), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build_candidate(args.source, args.output)


if __name__ == "__main__":
    main()
