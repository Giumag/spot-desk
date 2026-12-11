"""CI-only: identify exact Windows metadata or byte changes after each executable."""
import ctypes
from ctypes import wintypes
import hashlib
import msvcrt
import os
from pathlib import Path
import stat
import subprocess
import sys

from spotdesk.dependency_runtime import activate, managed_ffmpeg, validate_runtime
from spotdesk.dependency_manifest import native_assets
from spotdesk.windows_publication import open_regular_read, _query


class StandardInfo(ctypes.Structure):
    _fields_ = [("allocation", ctypes.c_longlong), ("size", ctypes.c_longlong),
                ("links", wintypes.DWORD), ("delete_pending", ctypes.c_ubyte),
                ("directory", ctypes.c_ubyte)]


def report(label, directory):
    print("CHECK", label, flush=True)
    for asset in native_assets():
        for binary in asset.binaries:
            path = directory / binary.name
            try:
                lst = path.lstat()
                print("LSTAT", binary.name, "mode", oct(lst.st_mode), "links", lst.st_nlink,
                      "attrs", hex(lst.st_file_attributes), "size", lst.st_size, flush=True)
                with open_regular_read(path) as stream:
                    fst = os.fstat(stream.fileno())
                    handle = msvcrt.get_osfhandle(stream.fileno())
                    info = StandardInfo()
                    if not _query(handle, 1, ctypes.byref(info), ctypes.sizeof(info)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    print("FSTAT", binary.name, "mode", oct(fst.st_mode), "links", fst.st_nlink,
                          "attrs", hex(fst.st_file_attributes), "size", fst.st_size, flush=True)
                    print("NATIVE", binary.name, "links", info.links, "size", info.size,
                          "delete_pending", info.delete_pending, "dir", info.directory, flush=True)
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    print("HASH", binary.name, digest, "matches", digest == binary.digest,
                          "expected size", binary.size, flush=True)
            except Exception as exc:
                print("ERROR", binary.name, type(exc).__name__, str(exc), flush=True)


def main():
    directory = Path(os.environ["SPOTDESK_CI_MANAGED_BIN"])
    activate(directory)
    os.environ["DENO_DIR"] = str(directory.parent.parent / "ci-deno-cache")
    report("before", directory)
    for name, args in [("ffmpeg.exe", ["-version"]), ("ffprobe.exe", ["-version"]),
                       ("deno.exe", ["--version"]), ("deno.exe", ["eval", "if (2 + 2 !== 4) Deno.exit(1)"])]:
        subprocess.run([str(directory / name), *args], check=True, timeout=30,
                       stdout=subprocess.DEVNULL)
        report(name + " " + args[0], directory)
    validate_runtime(managed_ffmpeg())


if __name__ == "__main__":
    main()
