"""Build a native onedir diagnostic executable, not an installer."""
from pathlib import Path
import PyInstaller.__main__
import yt_dlp


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    hooks = Path(yt_dlp.__file__).parent / "__pyinstaller"
    PyInstaller.__main__.run([
        str(root / "spotdesk" / "__main__.py"),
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
    ])
