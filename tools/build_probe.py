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
        # Pinned PyInstaller spec API: filter the Analysis TOC before COLLECT/BUNDLE.
        # Probe only; keep the other generated options unchanged.
        options = PyInstaller.__main__.generate_parser().parse_args(
            args + ["--specpath", directory])
        spec = Path(PyInstaller.__main__.run_makespec(**vars(options)))
        source = spec.read_text(encoding="utf-8")
        marker = "pyz = PYZ(a.pure)"
        if source.count(marker) != 1:
            raise RuntimeError("Unexpected generated spec template")
        filter_code = "from pathlib import PurePosixPath\nimport sys\nnames = {\"qicns\", \"qtga\", \"qtiff\", \"qwbmp\", \"qwebp\"}\nif sys.platform == \"darwin\":\n    expected = {\"lib\" + n + \".dylib\" for n in names | {\"qmacheif\", \"qmacjp2\"}}\nelse:\n    expected = {n + \".dll\" for n in names}\ndef omit_imageformat(entry):\n    path = PurePosixPath(entry[0].replace(chr(92), \"/\"))\n    return path.parent.name == \"imageformats\" and path.name.lower() in expected\nremoved = [entry for entry in a.binaries if omit_imageformat(entry)]\nif len(removed) != len(expected) or {PurePosixPath(e[0].replace(chr(92), \"/\")).name.lower() for e in removed} != expected:\n    raise RuntimeError(f\"Unexpected optional imageformats inventory: {removed}\")\na.binaries = [entry for entry in a.binaries if not omit_imageformat(entry)]\nprint(\"PASS: excluded only reviewed optional Qt imageformats plugins:\", sorted(expected), flush=True)\n\n"
        spec.write_text(source.replace(marker, filter_code + marker), encoding="utf-8")
        PyInstaller.__main__.run([str(spec), "--noconfirm",
                                  "--distpath", str(root / "dist"),
                                  "--workpath", str(root / "build")])
