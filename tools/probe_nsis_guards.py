"""Read-only diagnostic of exact installer guard commands through NSIS."""
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile
from tools.build_windows_installer import (
    download, ps_command, REGISTRY_CHECK, FILES_CHECK, FRESH_CHECK, ROOT,
)

if os.environ.get("GITHUB_ACTIONS") != "true":
    raise RuntimeError("CI only")
dest = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "SpotDesk"
if os.path.lexists(dest):
    raise RuntimeError("Existing installation; refusing diagnostic")
with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as folder:
    root = Path(folder)
    download("nsis-3.13.zip", root / "nsis.zip")
    # Exact previously reviewed vendor archive is hash-verified before extraction.
    with zipfile.ZipFile(root / "nsis.zip") as archive:
        archive.extractall(root)
    compiler = root / "nsis-3.13/makensis.exe"
    native = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    checks = [("registry", REGISTRY_CHECK), ("files", FILES_CHECK), ("fresh", FRESH_CHECK)]
    for name, code in checks:
        command = "& {$ErrorActionPreference='Stop';try{" + code + ";exit 0}catch{Write-Host $_;exit 1}}"
        result = subprocess.run([str(native), "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, text=True, timeout=30)
        print("DIRECT", name, result.returncode, result.stdout, result.stderr, flush=True)
    lines = ["CPU x86", "Unicode true", 'Name "SpotDesk guard diagnostic"',
             'OutFile "guard.exe"', f'InstallDir "{ROOT}"',
             "RequestExecutionLevel user", "Section",
             f'  StrCmp $INSTDIR "{ROOT}" +3', "  SetErrorLevel 10", "  Quit"]
    for index, (name, code) in enumerate(checks):
        lines += ["  ClearErrors", ps_command(code), "  IfErrors 0 +3",
                  f"  SetErrorLevel {20 + index}", "  Quit",
                  "  StrCmp $0 0 +3", f"  SetErrorLevel {30 + index}", "  Quit"]
    lines += ["  SetErrorLevel 0", "SectionEnd"]
    (root / "guard.nsi").write_text("\n".join(lines), encoding="utf-8")
    print("SCRIPT:", "\n".join(lines), flush=True)
    subprocess.run([str(compiler), "/V4", "guard.nsi"], cwd=root, check=True, timeout=45)
    result = subprocess.run([str(root / "guard.exe"), "/S"], cwd=root, timeout=60)
    print("NSIS GUARD RESULT:", result.returncode, flush=True)
    if os.path.lexists(dest):
        raise RuntimeError("Unexpected destination mutation")
    if result.returncode:
        raise RuntimeError(f"Guard failed: {result.returncode}")
