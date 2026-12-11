"""Build the smallest Qt GUI-subsystem probe; no application bundle or uploads."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import PyInstaller.__main__


def main():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="windowed-ipc-") as directory:
        temp = Path(directory)
        PyInstaller.__main__.run([
            str(root / "tools/windowed_ipc_probe.py"), "--paths", str(root),
            "--name", "WindowedIPCProbe", "--onedir", "--windowed",
            "--distpath", str(temp / "dist"), "--workpath", str(temp / "build"),
            "--specpath", str(temp), "--noconfirm",
        ])
        binary = temp / "dist/WindowedIPCProbe/WindowedIPCProbe.exe"
        report = temp / "result.json"
        subprocess.run([str(binary), str(report)], cwd=temp, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=60)
        result = json.loads(report.read_text(encoding="utf-8"))
        print(json.dumps(result, indent=2, ensure_ascii=True), flush=True)
        if not result["passed"]:
            raise RuntimeError("Windowed bootloader did not preserve guarded IPC")
        print("PASS: native Windows GUI subsystem and guarded JSON pipes", flush=True)


if __name__ == "__main__":
    main()
