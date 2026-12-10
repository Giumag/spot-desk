import socket
import sys
import time
import unittest

from PySide6.QtCore import QCoreApplication, QProcess

from spotdesk.process_guard import configure_process, cancel_running_process


@unittest.skipUnless(sys.platform in ("win32", "darwin"), "Target platforms only")
class ProcessGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_cancel_stops_worker_and_listening_child(self):
        process = QProcess()
        configure_process(process)
        process.start(sys.executable, ["-m", "tools.process_tree_fixture"])
        try:
            self.assertTrue(process.waitForStarted(5000), process.errorString())
            deadline = time.monotonic() + 8
            output = b""
            while b"\n" not in output and time.monotonic() < deadline:
                process.waitForReadyRead(200)
                output += bytes(process.readAllStandardOutput())
                if process.state() == QProcess.ProcessState.NotRunning:
                    break
            self.assertIn(b"\n", output, bytes(process.readAllStandardError()))
            port = int(output.splitlines()[0])
            self.assertGreater(port, 0)
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
            cancel_running_process(process)
            self.assertTrue(
                process.state() == QProcess.ProcessState.NotRunning
                or process.waitForFinished(5000)
            )
            # A refused connection proves the listening child stopped; a timeout
            # alone would not (e.g. a full backlog). Child has a 20s safety exit.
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
                process.kill()
                process.waitForFinished(5000)
