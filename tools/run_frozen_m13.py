"""Launch the diagnostic executable without repository cwd or toolchain PATH."""
import os
from pathlib import Path
import subprocess
import sys


def main():
    exe = Path("dist/SpotDeskProbe") / ("SpotDeskProbe.exe" if sys.platform == "win32" else "SpotDeskProbe")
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
                       env=env, check=True, timeout=900)


if __name__ == "__main__":
    main()
