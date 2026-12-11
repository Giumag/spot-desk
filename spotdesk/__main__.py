"""Entry point for the development packaging probe and worker dispatch."""
import multiprocessing
import os
import sys


def main():
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        # The Windows bundle intentionally contains only the Python scorer.
        os.environ["RAPIDFUZZ_IMPLEMENTATION"] = "python"
    if len(sys.argv) > 1 and sys.argv[1] == "--preview-worker":
        del sys.argv[1]
        from spotdesk.worker import main as worker_main

        return worker_main()
    if len(sys.argv) > 1 and sys.argv[1] == "--download-worker":
        del sys.argv[1]
        from spotdesk.download_probe import main as worker_main

        return worker_main()
    if len(sys.argv) > 1 and sys.argv[1] == "--verify-worker":
        del sys.argv[1]
        from spotdesk.duplicate_worker import main as worker_main

        return worker_main()
    if len(sys.argv) > 1 and sys.argv[1] == "--playlist-worker":
        del sys.argv[1]
        from spotdesk.playlist_worker import main as worker_main

        return worker_main()
    if sys.argv[1:] == ["--smoke"]:
        return smoke()
    managed = sys.argv[1:] == ["--managed-setup"] or (len(sys.argv) == 1 and getattr(sys, "frozen", False))
    if len(sys.argv) != 1 and sys.argv[1:] != ["--managed-setup"]:
        print("Unknown arguments", file=sys.stderr)
        return 2
    from spotdesk.window import run

    return run(managed=managed)


def smoke():
    import tempfile
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    from spotdesk.window import MainWindow
    from spotdl._version import __version__
    from spotdl.download.downloader import Downloader
    from spotdl.utils.search import get_simple_songs
    from spotdesk.preview_process import PreviewProcess
    from spotdesk.download_process import DownloadProcess

    app = QApplication([])
    from PySide6.QtGui import QImage, QImageReader
    formats = {bytes(value).decode("ascii").lower() for value in QImageReader.supportedImageFormats()}
    if not {"png", "jpeg", "gif", "ico", "svg"} <= formats:
        raise RuntimeError(f"Required Qt image formats missing: {formats}")
    with tempfile.TemporaryDirectory() as images:
        from pathlib import Path
        image = QImage(16, 16, QImage.Format.Format_RGB32)
        image.fill(0xff336699)
        for extension in ("png", "jpg"):
            path = Path(images) / ("sample." + extension)
            if not image.save(str(path)) or QImage(str(path)).size() != image.size():
                raise RuntimeError(f"Qt image round trip failed: {extension}")
    print("PASS: retained Qt image formats and PNG/JPEG round trips.", flush=True)
    window = MainWindow()
    window.show()
    app.processEvents()
    if window.download_button.isEnabled():
        raise RuntimeError("Download must be disabled before preview and consent")
    if window.windowIcon().pixmap(32, 32).isNull():
        raise RuntimeError("SpotDesk icon is missing or unreadable")
    window.close()
    print(f"Qt Widgets and spotDL {__version__} imports OK", flush=True)
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        from rapidfuzz import fuzz, process
        from spotdl.utils.formatter import ratio

        if (fuzz.ratio.__module__ != "rapidfuzz.fuzz_py"
                or ratio("Città di notte", "Città di notte") != 100.0
                or process.extractOne("abc", ["xyz", "abc"])[0] != "abc"):
            raise RuntimeError("Unexpected frozen RapidFuzz implementation")
        print("PASS: actual frozen upstream scorer uses Python RapidFuzz.", flush=True)

    def verify(controller, start, expected):
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        results = []
        controller.finished.connect(lambda result: (results.append(result), loop.quit()))
        start()
        if not results:
            timer.start(20000)
            loop.exec()
        timer.stop()
        if controller.busy:
            controller.cancel()
            controller._process.waitForFinished(5000)
        if len(results) != 1 or results[0].get("code") != expected:
            raise RuntimeError(f"Worker dispatch failed: {results}")

    preview = PreviewProcess()
    verify(preview, lambda: preview.start("invalid"), "invalid_link")
    print("Preview worker dispatch OK", flush=True)
    with tempfile.TemporaryDirectory() as root:
        download = DownloadProcess()
        verify(download, lambda: download.start("invalid", root, authorized=True),
               "invalid_input")
        from pathlib import Path
        from spotdesk.publication import Destination

        verification = DownloadProcess()
        verify(verification, lambda: verification.start_verification(
            Destination.capture(root), Path("missing.mp3"), {"url": "invalid"}, "ffmpeg"),
            "existing_unverified")
    print("Protected download and verification worker dispatch OK", flush=True)
    if sys.platform == "win32" and getattr(sys, "frozen", False) and os.environ.get("SPOTDESK_PROBE_CENTRAL_MSVC") == "1":
        import ctypes
        from ctypes import wintypes
        from pathlib import Path

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel.GetModuleHandleW.restype = wintypes.HMODULE
        kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
        kernel.GetModuleFileNameW.restype = wintypes.DWORD
        system = (Path(os.environ["SystemRoot"]) / "System32").resolve()
        loaded = set()
        for name in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
                     "vcruntime140.dll", "vcruntime140_1.dll"):
            handle = kernel.GetModuleHandleW(name)
            if not handle:
                continue
            buf = ctypes.create_unicode_buffer(32768)
            size = kernel.GetModuleFileNameW(handle, buf, len(buf))
            if not size or size >= len(buf):
                raise ctypes.WinError(ctypes.get_last_error())
            path = Path(buf.value).resolve(strict=True)
            print("Loaded central runtime:", name, path, flush=True)
            if path.parent != system:
                raise RuntimeError("Unexpected loaded MSVC runtime location")
            loaded.add(name)
        if loaded != {"msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
                      "vcruntime140.dll", "vcruntime140_1.dll"}:
            raise RuntimeError("Missing required central runtime evidence")
        print("PASS: actual frozen GUI uses System32 MSVC runtime.", flush=True)
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
