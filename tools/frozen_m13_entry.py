"""CI-only frozen M13 fixture entry. Never distribute or merge fixture dispatch."""
import multiprocessing
import os
from pathlib import Path
import sys


def main():
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Expected a frozen executable")
    if sys.platform == "win32" and len(sys.argv) > 1 and sys.argv[1] != "--fixture-worker":
        import ctypes

        if ctypes.windll.kernel32.GetConsoleWindow():
            raise RuntimeError("Unexpected console window")
    if sys.argv[1:] == ["--controlled-setup-check"]:
        from tools.check_managed_setup import setup

        setup()
        return 0
    if sys.argv[1:] == ["--controlled-gui-check"]:
        from tools.check_gui import check

        check()
        print("PASS: frozen offline GUI interactions.", flush=True)
        return 0
    if sys.argv[1:] == ["--controlled-managed-check"]:
        from importlib.util import find_spec
        from spotdesk.dependency_runtime import activate, managed_ffmpeg, validate_runtime
        from tools.check_curl_runtime import main as check_curl
        from tools.check_download import check_dependencies
        from tools.check_playlist_gui import main as check

        if find_spec("PIL._imagingft") is not None:
            raise RuntimeError("Pillow font extension unexpectedly bundled")
        directory = Path(os.environ["SPOTDESK_CI_MANAGED_BIN"])
        activate(directory)
        validate_runtime(managed_ffmpeg())
        os.environ["DENO_DIR"] = str(directory.parent.parent / "frozen-deno-cache")
        check_curl()
        check_dependencies()
        deno = directory / ("deno.exe" if sys.platform == "win32" else "deno")
        assert deno.lstat().st_nlink == 1
        assert validate_runtime(managed_ffmpeg()) == managed_ffmpeg()
        check()
        print("PASS: frozen managed runtime, real guarded audio and GUI queue/playlist.", flush=True)
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == "--fixture-worker":
        del sys.argv[1]
        from tools.playlist_gui_fixture import main as worker

        return worker()
    from spotdesk.__main__ import main as app_main

    return app_main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
