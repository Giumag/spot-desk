"""Verify the actual non-fixture desktop package on a native runner."""
import os
from pathlib import Path
import plistlib
import struct
import subprocess
import sys


def main():
    dist = Path("dist").resolve()
    env = os.environ.copy()
    env.pop("SPOTDESK_MANAGED_BIN", None)
    if sys.platform == "win32":
        binary = dist / "SpotDeskProbe/SpotDeskProbe.exe"
        with binary.open("rb") as file:
            file.seek(0x3c)
            offset = struct.unpack("<I", file.read(4))[0]
            file.seek(offset)
            assert file.read(4) == b"PE\0\0"
            assert struct.unpack("<H", file.read(2))[0] == 0x8664
            file.seek(offset + 24 + 68)
            assert struct.unpack("<H", file.read(2))[0] == 2, "Expected GUI subsystem"
        windows = Path(os.environ["SystemRoot"])
        paths = (windows / "System32", windows)
        # A conflicting inherited setting must not select excluded native modules.
        env["RAPIDFUZZ_IMPLEMENTATION"] = "cpp"
        print("PASS: native x64 Windows GUI subsystem.", flush=True)
    elif sys.platform == "darwin":
        bundle = dist / "SpotDeskProbe.app"
        with (bundle / "Contents/Info.plist").open("rb") as file:
            info = plistlib.load(file)
        assert info["CFBundlePackageType"] == "APPL"
        assert info["CFBundleIdentifier"] == "io.github.giumag.spotdesk"
        binary = bundle / "Contents/MacOS" / info["CFBundleExecutable"]
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(bundle)],
                       check=True, timeout=120)
        architectures = subprocess.check_output(["/usr/bin/lipo", str(binary), "-archs"], text=True).split()
        if architectures != ["arm64"]:
            raise RuntimeError(f"Unexpected executable architectures: {architectures}")
        print("Verified architecture:", architectures[0], flush=True)
        paths = tuple(Path(p) for p in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"))
        print("PASS: macOS ARM64 app, local code signature (not notarization).", flush=True)
        physical = [p for p in bundle.rglob("*") if p.is_file() and not p.is_symlink()]
        if any("_imagingft" in p.name.lower() for p in physical):
            raise RuntimeError("Excluded Pillow extension present in app bundle")
        print("Actual app bytes:", sum(p.stat().st_size for p in physical), flush=True)
    else:
        raise RuntimeError("Unsupported native target")
    env["PATH"] = os.pathsep.join(map(str, paths))
    completed = subprocess.run([str(binary.resolve(strict=True)), "--smoke"],
                               cwd=os.environ["RUNNER_TEMP"], env=env,
                               stdin=subprocess.DEVNULL, capture_output=True,
                               timeout=120)
    print(completed.stdout.decode("utf-8", errors="replace"), flush=True)
    print(completed.stderr.decode("utf-8", errors="replace"), flush=True)
    completed.check_returncode()
    for expected in (b"imports OK", b"Preview worker dispatch OK",
                     b"Protected download and verification worker dispatch OK"):
        if expected not in completed.stdout:
            raise RuntimeError("Missing application smoke evidence")
    if sys.platform == "win32" and b"actual frozen upstream scorer uses Python RapidFuzz" not in completed.stdout:
        raise RuntimeError("Missing frozen Windows Python scorer evidence")
    print("PASS: actual application entry and guarded worker IPC; no fixture dispatch.", flush=True)


if __name__ == "__main__":
    main()
