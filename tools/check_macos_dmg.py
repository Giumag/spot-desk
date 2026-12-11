"""Disposable CI check of the actual native DMG candidate."""
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import tempfile


from tools.build_macos_dmg import build_candidate, command, digest, inventory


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
    mount = work / "mount"
    installed = work / "Applications"
    for folder in (mount, installed):
        folder.mkdir()
    sentinel = installed / "preserve.txt"
    sentinel.write_bytes(b"unrelated user file")
    image = work / "SpotDesk-Candidate.dmg"
    image.write_bytes(b"existing image")
    try:
        build_candidate(source, image)
    except FileExistsError:
        pass
    else:
        raise RuntimeError("Existing output was accepted")
    if image.read_bytes() != b"existing image":
        raise RuntimeError("Existing output changed")
    image.unlink()
    build_candidate(source, image)
    command("/usr/bin/hdiutil", "verify", str(image))
    command("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse",
            "-mountpoint", str(mount), str(image))
    try:
        if not os.path.ismount(mount):
            raise RuntimeError("Expected disk image mount is missing")
        if not (mount / "Applications").is_symlink() or os.readlink(mount / "Applications") != "/Applications":
            raise RuntimeError("Incorrect Applications shortcut")
        if set(p.name for p in mount.iterdir()) - {source.name, "Applications", ".DS_Store", ".Trashes", ".fseventsd", ".Spotlight-V100"}:
            raise RuntimeError("Unexpected mounted image content")
        if inventory(mount / source.name) != expected:
            raise RuntimeError("Mounted bundle differs from original")
        print("PASS: verified DMG and mounted exact app inventory.", flush=True)
        copied = installed / source.name
        command("/usr/bin/ditto", str(mount / source.name), str(copied))
    finally:
        command("/usr/bin/hdiutil", "detach", str(mount))
    if os.path.ismount(mount):
        raise RuntimeError("Disk image is still mounted")
    if inventory(copied) != expected or inventory(source) != expected or sentinel.read_bytes() != b"unrelated user file":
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
                    b"Protected download and verification worker dispatch OK",
                    b"retained Qt image formats"):
        if message not in result.stdout:
            raise RuntimeError("Missing copied application smoke evidence")
    print("PASS: copied exact app, detached image, valid local signature and guarded worker IPC.", flush=True)
    print("DMG bytes:", image.stat().st_size, "SHA256:", digest(image), flush=True)
    print("Candidate only: no notarization, clean-host or distribution clearance.", flush=True)


if __name__ == "__main__":
    main()
