"""CI-only install/uninstall of the actual frozen app, without live setup."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run():
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Disposable Windows CI only")
    dist = Path("dist").resolve(strict=True)
    source = dist / "SpotDeskProbe"
    installer = dist / "installer-diagnostic/SpotDesk-Installer-Diagnostic.exe"
    home = Path(os.environ["LOCALAPPDATA"])
    target = home / "Programs/SpotDesk-Installer-Diagnostic"
    sibling = home / "SpotDesk-Installer-Diagnostic-Preservation"
    shortcut = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/SpotDesk Installer Diagnostic.lnk"
    if any(p.exists() or p.is_symlink() for p in (target, sibling, shortcut)):
        raise RuntimeError("Diagnostic paths already exist; refuse to overwrite")
    if not (source / "SpotDeskProbe.exe").is_file() or not installer.is_file():
        raise RuntimeError("Missing compiled inputs")
    expected = {p.relative_to(source): digest(p) for p in source.rglob("*") if p.is_file()}
    sibling.mkdir()
    external = sibling / "preserve.txt"
    external.write_bytes(b"outside installation")
    options = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    subprocess.run([str(installer), "/SP-", *options, "/LANG=italian"],
                   check=True, timeout=180)
    for name, value in expected.items():
        path = target / name
        if not path.is_file() or digest(path) != value:
            raise RuntimeError(f"Installed file differs: {name}")
    if not shortcut.is_file():
        raise RuntimeError("Missing current-user Start menu shortcut")
    print("PASS: installed exact frozen payload and current-user shortcut.", flush=True)
    env = os.environ.copy()
    env.pop("SPOTDESK_MANAGED_BIN", None)
    env["QT_QPA_PLATFORM"] = "offscreen"
    windows = Path(env["SYSTEMROOT"])
    env["PATH"] = os.pathsep.join(map(str, (windows / "System32", windows)))
    result = subprocess.run([str(target / "SpotDeskProbe.exe"), "--smoke"],
                            cwd=sibling, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=120)
    print(result.stdout.decode("utf-8", errors="replace"), flush=True)
    print(result.stderr.decode("utf-8", errors="replace"), flush=True)
    result.check_returncode()
    for message in (b"imports OK", b"Preview worker dispatch OK",
                    b"Protected download and verification worker dispatch OK"):
        if message not in result.stdout:
            raise RuntimeError("Missing installed application smoke evidence")
    internal = target / "unrelated-user-file.txt"
    internal.write_bytes(b"inside installation, not installed by setup")
    uninstallers = list(target.glob("unins*.exe"))
    if len(uninstallers) != 1:
        raise RuntimeError("Unexpected uninstaller inventory")
    subprocess.run([str(uninstallers[0]), *options], check=True, timeout=180)
    # The uninstaller's temporary child may remove the original after exit.
    if any((target / name).exists() for name in expected):
        raise RuntimeError("Installed payload still present")
    if shortcut.exists():
        raise RuntimeError("Shortcut still present")
    if internal.read_bytes() != b"inside installation, not installed by setup" or external.read_bytes() != b"outside installation":
        raise RuntimeError("Uninstall changed unrelated files")
    print("PASS: uninstall removed payload and shortcut, preserved both unrelated files.", flush=True)
    print("Installer bytes:", installer.stat().st_size, "SHA256:", digest(installer), flush=True)
    print("Diagnostic only: no clean-host, minimum-OS or distribution clearance.", flush=True)


if __name__ == "__main__":
    run()
