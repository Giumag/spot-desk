"""Launch the diagnostic executable without repository cwd or toolchain PATH."""
import os
from pathlib import Path
import subprocess
import sys


def main():
    exe = Path("dist/SpotDeskProbe") / ("SpotDeskProbe.exe" if sys.platform == "win32" else "SpotDeskProbe")
    if sys.platform == "darwin":
        import plistlib

        bundle = Path("dist/SpotDeskProbe.app")
        with (bundle / "Contents/Info.plist").open("rb") as file:
            info = plistlib.load(file)
        assert info["CFBundlePackageType"] == "APPL"
        exe = bundle / "Contents/MacOS" / info["CFBundleExecutable"]
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(bundle)],
                       check=True, timeout=120)
    else:
        import struct

        with exe.open("rb") as file:
            file.seek(0x3c)
            offset = struct.unpack("<I", file.read(4))[0]
            file.seek(offset + 24 + 68)
            assert struct.unpack("<H", file.read(2))[0] == 2, "Expected Windows GUI subsystem"
    exe = exe.resolve(strict=True)
    env = os.environ.copy()
    if sys.platform == "win32":
        windows = Path(os.environ["SystemRoot"])
        paths = (windows / "System32", windows)
    else:
        paths = tuple(Path(p) for p in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"))
    env["PATH"] = os.pathsep.join(map(str, paths))
    env.pop("SPOTDESK_MANAGED_BIN", None)
    if sys.argv[1:] == ["--setup"]:
        modes = ("--smoke", "--controlled-gui-check", "--controlled-setup-check")
    elif sys.argv[1:] == ["--audio"]:
        modes = ("--controlled-managed-check",)
    else:
        raise ValueError("Expected --setup or --audio")
    for mode in modes:
        subprocess.run([str(exe), mode], cwd=os.environ["RUNNER_TEMP"],
                       env=env, stdin=subprocess.DEVNULL, check=True, timeout=900)


if __name__ == "__main__":
    main()
