"""Build a native onedir diagnostic executable, not an installer."""
import argparse
import os
from pathlib import Path
import sys
import PyInstaller.__main__
import yt_dlp


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controlled-fixture", action="store_true")
    args = parser.parse_args()
    # Do not let dependency analysis pick arbitrary DLLs from unrelated
    # software on a Windows build machine (e.g. MySQL or a JDK).
    if sys.platform == "win32":
        windows = Path(os.environ["SystemRoot"])
        python = Path(sys.base_prefix)
        paths = [Path(sys.executable).parent, python, python / "DLLs",
                 windows / "System32", windows]
        os.environ["PATH"] = os.pathsep.join(str(p) for p in paths if p.is_dir())
        print("Restricted Windows build PATH:", os.environ["PATH"], flush=True)
    root = Path(__file__).resolve().parents[1]
    hooks = Path(yt_dlp.__file__).parent / "__pyinstaller"
    entry = root / ("tools/frozen_download_entry.py" if args.controlled_fixture else "spotdesk/__main__.py")
    options = ["--exclude-module", "PIL._imagingft"] if args.controlled_fixture else []
    PyInstaller.__main__.run([
        str(entry),
        "--paths", str(root),
        "--name", "SpotDeskProbe",
        "--onedir", "--console", "--noconfirm",
        "--additional-hooks-dir", str(hooks),
        "--collect-all", "spotdl",
        "--collect-all", "spotapi",
        "--collect-all", "curl_cffi",
        "--collect-all", "ytmusicapi",
        "--collect-all", "pykakasi",
        "--collect-all", "yt_dlp_ejs",
        "--copy-metadata", "spotdl",
        "--copy-metadata", "yt-dlp",
        *options,
    ])
