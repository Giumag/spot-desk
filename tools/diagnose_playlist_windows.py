"""Temporary CI probe of the synthetic playlist failure; never merge."""
import linecache
from pathlib import Path
import sys
import unittest

from spotdesk import duplicates


def trace(frame, event, arg):
    if frame.f_code.co_filename != duplicates.__file__:
        return None
    if frame.f_code.co_name == "verified_existing_mp3":
        if event == "exception":
            print("verification exception:", arg[0].__name__, str(arg[1]), flush=True)
        if event == "return":
            print("verification result:", arg, "line:", frame.f_lineno,
                  linecache.getline(frame.f_code.co_filename, frame.f_lineno).strip(), flush=True)
            if arg is None:
                for key in ("relative", "expected", "duration", "path", "before", "snapshot",
                            "decoded", "current", "chain", "matches", "flags", "parent"):
                    if key in frame.f_locals:
                        print(key, repr(frame.f_locals[key]), flush=True)
                audio = frame.f_locals.get("audio")
                tags = frame.f_locals.get("tags")
                if audio is not None:
                    print("parsed length:", audio.info.length, "WOAS:", tags, flush=True)
    elif frame.f_code.co_name == "_file_snapshot" and event == "return":
        print("file snapshot:", arg, flush=True)
    elif frame.f_code.co_name == "_decode_seconds":
        if event == "return":
            print("decoded seconds:", arg, flush=True)
        if event == "exception":
            print("decode exception:", arg[0].__name__, str(arg[1]), flush=True)
    return trace


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    suite = unittest.defaultTestLoader.loadTestsFromName(
        "test_playlist_update.PlaylistUpdateTests.test_real_audio_reorder_and_add")
    sys.settrace(trace)
    try:
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        sys.settrace(None)
    if result.skipped:
        raise RuntimeError("The diagnostic must execute with FFmpeg")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
