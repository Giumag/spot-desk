"""CI-only DMG round trip; never install into the real Applications folder."""
import hashlib
import os
from pathlib import Path
import platform
import plistlib
import stat
import subprocess
import tempfile


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    entries = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(directory) / name
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                value = ("link", os.readlink(path))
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


def main():
    if platform.system() != "Darwin" or platform.machine() != "arm64" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Disposable native macOS CI only")
    source = Path("dist/SpotDeskProbe.app").resolve(strict=True)
    expected = inventory(source)
    if not expected:
        raise RuntimeError("Empty source application")
    # Runner-owned scratch directory is disposable. Do not recursively remove
    # a directory that might still be a mounted volume if detach fails.
    work = Path(tempfile.mkdtemp(prefix="spotdesk-dmg-", dir=os.environ["RUNNER_TEMP"]))
    staging = work / "staging"
    mount = work / "mount"
    installed = work / "Applications"
    for folder in (staging, mount, installed):
        folder.mkdir()
    sentinel = installed / "preserve.txt"
    sentinel.write_bytes(b"unrelated user file")
    command("/usr/bin/ditto", str(source), str(staging / source.name))
    (staging / "Applications").symlink_to("/Applications")
    image = work / "SpotDesk-Diagnostic.dmg"
    command("/usr/bin/hdiutil", "create", "-volname", "SpotDesk Diagnostic",
            "-srcfolder", str(staging), "-fs", "HFS+", "-format", "UDZO", str(image))
    command("/usr/bin/hdiutil", "verify", str(image))
    command("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse",
            "-mountpoint", str(mount), str(image))
    try:
        if not os.path.ismount(mount):
            raise RuntimeError("Expected disk image mount is missing")
        if not (mount / "Applications").is_symlink() or os.readlink(mount / "Applications") != "/Applications":
            raise RuntimeError("Incorrect Applications shortcut")
        if inventory(mount / source.name) != expected:
            raise RuntimeError("Mounted bundle differs from original")
        print("PASS: verified DMG and mounted exact app inventory.", flush=True)
        copied = installed / source.name
        command("/usr/bin/ditto", str(mount / source.name), str(copied))
    finally:
        command("/usr/bin/hdiutil", "detach", str(mount))
    if os.path.ismount(mount):
        raise RuntimeError("Disk image is still mounted")
    if inventory(copied) != expected or sentinel.read_bytes() != b"unrelated user file":
        raise RuntimeError("Copied app differs or unrelated file changed")
    command("/usr/bin/codesign", "--verify", "--deep", "--strict", str(copied))
    with (copied / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    executable = copied / "Contents/MacOS" / info["CFBundleExecutable"]
    architectures = subprocess.check_output(["/usr/bin/lipo", str(executable), "-archs"], text=True).split()
    if architectures != ["arm64"]:
        raise RuntimeError(f"Unexpected executable architectures: {architectures}")
    env = os.environ.copy()
    env.pop("SPOTDESK_MANAGED_BIN", None)
    env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    env["QT_QPA_PLATFORM"] = "offscreen"
    result = command(str(executable), "--smoke", cwd=work, env=env,
                     stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    print(result.stdout.decode("utf-8", errors="replace"), flush=True)
    print(result.stderr.decode("utf-8", errors="replace"), flush=True)
    for message in (b"imports OK", b"Preview worker dispatch OK",
                    b"Protected download and verification worker dispatch OK"):
        if message not in result.stdout:
            raise RuntimeError("Missing copied application smoke evidence")
    print("PASS: copied exact app, detached image, valid local signature and guarded worker IPC.", flush=True)
    print("DMG bytes:", image.stat().st_size, "SHA256:", digest(image), flush=True)
    print("Diagnostic only: no notarization, clean-host or distribution clearance.", flush=True)


if __name__ == "__main__":
    main()
