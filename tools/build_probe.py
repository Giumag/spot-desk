"""Build a native onedir diagnostic executable, not an installer."""
import os
from pathlib import Path
import sys
import tempfile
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
    args = [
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
    ]
    if sys.platform == "win32":
        # RapidFuzz supports a Python implementation. Avoid redistributing
        # its optional C++ extensions and their private MSVC runtime.
        for module in ("_feature_detector_cpp", "distance._initialize_cpp", "distance.metrics_cpp",
                       "distance.metrics_cpp_avx2", "fuzz_cpp", "fuzz_cpp_avx2",
                       "process_cpp_impl", "utils_cpp"):
            args.extend(["--exclude-module", f"rapidfuzz.{module}"])
    # Use the same vector artwork for the window and both native bundle icons.
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    icon = root / "spotdesk" / "icon.svg"
    renderer = QSvgRenderer(str(icon))
    if not renderer.isValid():
        raise RuntimeError("Invalid SpotDesk SVG icon")
    image = QImage(1024, 1024, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
    finally:
        painter.end()
    with tempfile.TemporaryDirectory(prefix="spotdesk-icon-") as directory:
        png = Path(directory) / "spotdesk.png"
        if not image.save(str(png)):
            raise RuntimeError("Could not render SpotDesk bundle icon")
        args.extend(["--add-data", f"{icon}:spotdesk", "--icon", str(png)])
        PyInstaller.__main__.run(args)
