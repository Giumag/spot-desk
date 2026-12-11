"""Diagnose managed runtime rejection using only synthetic CI audio."""
import os
from pathlib import Path
import subprocess
import sys
import traceback
from unittest.mock import patch

from spotdesk import dependency_runtime as runtime


def check(label):
    directory = runtime.managed_directory()
    print("CHECK", label, repr(str(directory)), repr(runtime.managed_ffmpeg()), flush=True)
    print("MEMBERS", sorted(p.name for p in directory.iterdir()), flush=True)
    print("CANONICAL", repr(str(directory.parent.resolve(strict=True) / directory.name)), flush=True)
    print("MACHINE", runtime.native_assets()[0].binaries[0].name, flush=True)
    try:
        runtime.validate_runtime(runtime.managed_ffmpeg())
    except Exception:
        traceback.print_exc()
        raise


def worker():
    from tools import check_download
    from spotdesk import download_probe

    check("fresh child")
    original = download_probe.validate_runtime

    def diagnostic(ffmpeg):
        print("WORKER ARG", repr(ffmpeg), "EXPECTED", repr(runtime.managed_ffmpeg()), flush=True)
        try:
            return original(ffmpeg)
        except Exception:
            traceback.print_exc()
            raise

    sys.argv = [sys.argv[0], "--format", "mp3", "--bitrate", "auto"]
    with patch.object(download_probe, "validate_runtime", side_effect=diagnostic):
        check_download.main()


def main():
    directory = Path(os.environ["SPOTDESK_CI_MANAGED_BIN"])
    runtime.activate(directory)
    os.environ["DENO_DIR"] = str(directory.parent.parent / "ci-deno-cache")
    check("parent before execution")
    from tools.check_download import check_dependencies

    check_dependencies()
    check("parent after versions and eval")
    subprocess.run([sys.executable, "-m", "tools.diagnose_managed_runtime", "--child"],
                   check=True, timeout=180)


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        worker()
    else:
        main()
