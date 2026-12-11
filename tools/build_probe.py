"""Build a native onedir diagnostic executable, not an installer."""
import os
from pathlib import Path
import sys
import PyInstaller.__main__
import yt_dlp


if __name__ == "__main__":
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
    PyInstaller.__main__.run([
        str(root / "spotdesk" / "__main__.py"),
        "--paths", str(root),
        "--name", "SpotDeskProbe",
        "--onedir", "--windowed", "--noconfirm",
        "--exclude-module", "PIL._imagingft",
        "--osx-bundle-identifier", "io.github.giumag.spotdesk",
        "--additional-hooks-dir", str(hooks),
        "--collect-all", "spotdl",
        "--collect-all", "spotapi",
        "--collect-all", "curl_cffi",
        "--collect-all", "ytmusicapi",
        "--collect-all", "pykakasi",
        "--collect-all", "yt_dlp_ejs",
        "--copy-metadata", "spotdl",
        "--copy-metadata", "yt-dlp",
    ])
