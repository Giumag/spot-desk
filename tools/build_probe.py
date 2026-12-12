"""Build the native development bundle or an owner-local review installer."""
import argparse
import hashlib
import os
import platform
from pathlib import Path
import sys
import tempfile
import PyInstaller.__main__
import yt_dlp


def omit_reviewed_renderer(root):
    """Reuse the exact renderer omission validated by run 48971803481."""
    import pefile
    from tools.stage_windows_runtime import inventory

    before = inventory(root)
    dll = root / "_internal/PySide6/opengl32sw.dll"
    matches = [key for key, (name, digest) in before.items()
               if Path(name).name.casefold() == "opengl32sw.dll"]
    key = "_internal/pyside6/opengl32sw.dll"
    expected = "f1bc949f81f758f4c22357cf157e30409caf104d3c6b7293c15bd27c79434b9b"
    if matches != [key] or before[key][1] != expected:
        raise RuntimeError("Unexpected renderer inventory or identity")
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".dll", ".pyd", ".exe"} or path == dll:
            continue
        with pefile.PE(str(path), fast_load=True) as pe:
            pe.parse_data_directories(directories=[
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
            for attr in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
                if any(row.dll.lower() == b"opengl32sw.dll" for row in getattr(pe, attr, ())):
                    raise RuntimeError(f"Static or delay-loaded renderer import in {path}")
    if hashlib.sha256(dll.read_bytes()).hexdigest() != expected or inventory(root) != before:
        raise RuntimeError("Candidate changed during inspection")
    dll.unlink()
    if inventory(root) != {name: item for name, item in before.items() if name != key}:
        raise RuntimeError("Unexpected payload change")
    print("PASS: reviewed renderer omitted; physical acceptance required", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raster-only", action="store_true",
                        help="Windows physical review only; omit exact Mesa renderer from fresh output")
    parser.add_argument("--owner-installer", action="store_true",
                        help="Build one native installer for private offline owner acceptance")
    cli = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if cli.raster_only and sys.platform != "win32":
        parser.error("--raster-only is Windows-only")
    if cli.owner_installer:
        if (sys.platform, platform.machine().lower()) not in {
                ("win32", "amd64"), ("darwin", "arm64")}:
            parser.error("Owner installer requires native Windows x64 or macOS ARM64")
        if sys.version_info[:2] != (3, 13):
            parser.error("Use native CPython 3.13 and the platform build lock")
    if cli.raster_only or cli.owner_installer:
        if any(os.path.lexists(root / name) for name in ("dist", "build")):
            parser.error("Owner/raster build requires a fresh checkout without dist or build")
    raster_only = cli.raster_only or (cli.owner_installer and sys.platform == "win32")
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
        # Keep the other generated options unchanged.
        spec_options = PyInstaller.__main__.generate_parser().parse_args(
            args + ["--specpath", directory])
        spec = Path(PyInstaller.__main__.run_makespec(**vars(spec_options)))
        source = spec.read_text(encoding="utf-8")
        marker = "pyz = PYZ(a.pure)"
        if source.count(marker) != 1:
            raise RuntimeError("Unexpected generated spec template")
        filter_code = """\
from pathlib import PurePosixPath
import sys
names = {"qicns", "qtga", "qtiff", "qwbmp", "qwebp"}
if sys.platform == "darwin":
    expected = {"lib" + n + ".dylib" for n in names | {"qmacheif", "qmacjp2"}}
else:
    expected = {n + ".dll" for n in names}
def omit_imageformat(entry):
    path = PurePosixPath(entry[0].replace(chr(92), "/"))
    return path.parent.name == "imageformats" and path.name.lower() in expected
removed = [entry for entry in a.binaries if omit_imageformat(entry)]
if len(removed) != len(expected) or {PurePosixPath(e[0].replace(chr(92), "/")).name.lower() for e in removed} != expected:
    raise RuntimeError(f"Unexpected optional imageformats inventory: {removed}")
a.binaries = [entry for entry in a.binaries if not omit_imageformat(entry)]
print("PASS: excluded only reviewed optional Qt imageformats plugins:", sorted(expected), flush=True)

"""
        spec.write_text(source.replace(marker, filter_code + marker), encoding="utf-8")
        PyInstaller.__main__.run([str(spec), "--noconfirm",
                                  "--distpath", str(root / "dist"),
                                  "--workpath", str(root / "build")])
    if raster_only:
        omit_reviewed_renderer(root / "dist/SpotDeskProbe")
    if cli.owner_installer:
        if sys.platform == "win32":
            from tools.build_windows_installer import compile_candidate
            output = root / "dist/SpotDesk-Setup-Candidate.exe"
            compile_candidate(root / "dist/SpotDeskProbe", output)
        else:
            from tools.build_macos_dmg import build_candidate
            output = root / "dist/SpotDesk-Candidate.dmg"
            build_candidate(root / "dist/SpotDeskProbe.app", output)
        print("Owner-local review installer:", output, flush=True)
        print("Private offline acceptance only. Do not consent to managed downloads or distribute.", flush=True)
