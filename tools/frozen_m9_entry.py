"""CI-only frozen M9 executable. Never distribute or merge fixture dispatch."""
import multiprocessing
import sys


def main():
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Expected a frozen executable")
    if sys.argv[1:] == ["--controlled-gui-check"]:
        from tools.check_gui import check
        check()
        print("PASS: frozen offline GUI interaction checks (including M9).", flush=True)
        return 0
    if sys.argv[1:] == ["--controlled-playlist-check"]:
        from importlib.util import find_spec
        if find_spec("PIL._imagingft") is not None:
            raise RuntimeError("Pillow font extension was unexpectedly bundled")
        from tools.check_curl_runtime import main as check_curl
        from tools.check_download import check_dependencies
        from tools.check_playlist_gui import main as check
        check_curl()
        check_dependencies()
        check()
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
