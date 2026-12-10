"""CI-only frozen entry point; never distribute this fixture executable."""
import multiprocessing
import sys


def main():
    if sys.argv[1:] == ["--controlled-download-check"]:
        if not getattr(sys, "frozen", False):
            raise RuntimeError("Expected a frozen executable")
        from importlib.util import find_spec
        if find_spec("PIL._imagingft") is not None:
            raise RuntimeError("Pillow font extension was unexpectedly bundled")
        from curl_cffi import Curl
        import re
        curl = Curl()
        try:
            version = curl.version().decode("ascii")
        finally:
            curl.close()
        print(version, flush=True)
        match = re.search(r"\bbrotli/(\d+)\.(\d+)\.(\d+)\b", version)
        if not match or tuple(map(int, match.groups())) < (1, 2, 1):
            raise RuntimeError("Native Brotli security floor not established")
        from tools.check_download import main as check
        check()
        return 0
    from spotdesk.__main__ import main as app_main
    return app_main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
