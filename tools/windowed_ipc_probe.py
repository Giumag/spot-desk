"""Small CI-only experiment: Windows GUI bootloader and guarded worker pipes."""
import ctypes as c
from ctypes import wintypes as w
import json
import multiprocessing
import os
import sys
import time

from PySide6.QtCore import QCoreApplication, QProcess
from spotdesk.process_guard import ProcessGuard, protect_worker


def has_console():
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.GetConsoleWindow.restype = w.HWND
    return bool(kernel.GetConsoleWindow())


def worker():
    # Report whether the actual windowed bootloader exposes redirected pipes,
    # before deciding if a separate console-worker executable is necessary.
    if sys.stdin is None or sys.stdout is None:
        return 21
    protect_worker()
    payload = json.load(sys.stdin)
    print(json.dumps({"echo": payload, "console": has_console()}), flush=True)
    return 0


def parent(report):
    result = {"parent_console": has_console(),
              "parent_streams": [getattr(sys, name) is not None
                                 for name in ("stdin", "stdout", "stderr")]}
    app = QCoreApplication([])
    process = QProcess()
    guard = ProcessGuard(process)
    try:
        process.start(sys.executable, ["--worker"])
        if not process.waitForStarted(10000):
            raise RuntimeError(process.errorString())
        if process.waitForReadyRead(500):
            raise RuntimeError("Worker spoke before authorization")
        payload = {"name": "SpotDesk – prova", "values": list(range(2000))}
        guard.authorize(json.dumps(payload).encode("utf-8"))
        deadline = time.monotonic() + 15
        output = b""
        while time.monotonic() < deadline:
            process.waitForReadyRead(200)
            output += bytes(process.readAllStandardOutput())
            if process.state() == QProcess.ProcessState.NotRunning:
                break
        result.update(exit_code=process.exitCode(),
                      normal_exit=process.exitStatus() == QProcess.ExitStatus.NormalExit,
                      stdout=output.decode("utf-8", errors="replace"),
                      stderr=bytes(process.readAllStandardError()).decode("utf-8", errors="replace"))
        if result["exit_code"] == 0:
            answer = json.loads(output)
            result["passed"] = answer == {"echo": payload, "console": False} and not result["parent_console"]
            result.pop("stdout")
        else:
            result["passed"] = False
    except Exception as exc:
        result.update(error=repr(exc), passed=False)
    finally:
        if process.state() != QProcess.ProcessState.NotRunning:
            guard.cancel()
            process.kill()
            process.waitForFinished(5000)
        guard.close()
        with open(report, "x", encoding="utf-8") as file:
            json.dump(result, file)
    # Diagnostic results are read by the console test harness, not a GUI print.
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(worker() if sys.argv[1:] == ["--worker"] else parent(sys.argv[1]))
