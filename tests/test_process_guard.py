import socket
from contextlib import contextmanager
import sys
import time
import unittest

from PySide6.QtCore import QCoreApplication, QProcess

from spotdesk.process_guard import ProcessGuard


@contextmanager
def windows_child_handle(pid, guard):
    """Check job membership and wait for the real process, not its TCP port."""
    import ctypes as c
    from ctypes import wintypes as w

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, c.POINTER(w.BOOL)]
    kernel.IsProcessInJob.restype = w.BOOL
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.WaitForSingleObject.restype = w.DWORD
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.CloseHandle.restype = w.BOOL
    # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    child = kernel.OpenProcess(0x00100000 | 0x1000, False, pid)
    if not child:
        raise c.WinError(c.get_last_error())
    try:
        _, job = guard._job
        member = w.BOOL()
        if not kernel.IsProcessInJob(child, job, c.byref(member)):
            raise c.WinError(c.get_last_error())
        if not member.value:
            raise AssertionError("Child is not a member of the protected job")
        if kernel.WaitForSingleObject(child, 0) != 0x102:
            raise AssertionError("Child is not running before cancellation")
        print(f"Verified Windows child {pid} is running in the protected job", flush=True)

        def wait(milliseconds):
            result = kernel.WaitForSingleObject(child, milliseconds)
            if result == 0xFFFFFFFF:
                raise c.WinError(c.get_last_error())
            return result

        yield wait
    finally:
        kernel.CloseHandle(child)


@unittest.skipUnless(sys.platform in ("win32", "darwin"), "Target platforms only")
class ProcessGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_cancel_stops_worker_and_listening_child(self):
        process = QProcess()
        guard = ProcessGuard(process)
        process.start(sys.executable, ["-m", "tools.process_tree_fixture"])
        try:
            self.assertTrue(process.waitForStarted(5000), process.errorString())
            guard.authorize()
            deadline = time.monotonic() + 8
            output = b""
            while b"\n" not in output and time.monotonic() < deadline:
                process.waitForReadyRead(200)
                output += bytes(process.readAllStandardOutput())
                if process.state() == QProcess.ProcessState.NotRunning:
                    break
            self.assertIn(b"\n", output, bytes(process.readAllStandardError()))
            child_pid, port = map(int, output.splitlines()[0].split())
            self.assertGreater(child_pid, 0)
            self.assertGreater(port, 0)
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
            if sys.platform == "win32":
                # Hold the exact child's native process handle before cancellation.
                # A TCP timeout is not a reliable Windows process-liveness signal.
                with windows_child_handle(child_pid, guard) as wait_for_exit:
                    guard.cancel()
                    self.assertTrue(
                        process.state() == QProcess.ProcessState.NotRunning
                        or process.waitForFinished(5000)
                    )
                    self.assertEqual(wait_for_exit(5000), 0,
                                     "Child process did not terminate")
            else:
                guard.cancel()
                self.assertTrue(
                    process.state() == QProcess.ProcessState.NotRunning
                    or process.waitForFinished(5000)
                )
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                            pass
                    except ConnectionRefusedError:
                        break
                    except TimeoutError:
                        pass
                    time.sleep(0.05)
                else:
                    self.fail("Child socket still not confirmed closed after cancellation")
        finally:
            if process.state() != QProcess.ProcessState.NotRunning:
                try:
                    guard.cancel()
                finally:
                    process.kill()
                    process.waitForFinished(5000)
            guard.close()

    def test_worker_cannot_spawn_before_authorization(self):
        process = QProcess()
        guard = ProcessGuard(process)
        process.start(sys.executable, ["-m", "tools.process_tree_fixture"])
        try:
            self.assertTrue(process.waitForStarted(5000), process.errorString())
            self.assertFalse(process.waitForReadyRead(500))
            self.assertEqual(bytes(process.readAllStandardOutput()), b"")
            guard.cancel()
            self.assertTrue(
                process.state() == QProcess.ProcessState.NotRunning
                or process.waitForFinished(5000)
            )
        finally:
            if process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(5000)
            guard.close()
