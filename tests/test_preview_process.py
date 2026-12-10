import sys
import unittest
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from spotdesk.preview_process import PreviewProcess


class PreviewProcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def run_process(self, command=None, cancel=False, url="invalid"):
        process = PreviewProcess()
        loop = QEventLoop()
        results = []
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        def completed(result):
            results.append(result)
            loop.quit()

        process.finished.connect(completed)
        if command is not None:
            process._command = lambda url: command
        try:
            process.start(url)
            if cancel:
                self.assertTrue(process.busy)
                with self.assertRaises(RuntimeError):
                    process.start(url)
                process.cancel()
            if not results:
                timer.start(10000)
                loop.exec()
            self.assertEqual(len(results), 1)
            self.assertFalse(process.busy)
            return results[0]
        finally:
            timer.stop()
            if process.busy:
                process.cancel()
                process._process.waitForFinished(5000)

    def test_real_worker_rejects_invalid_link(self):
        result = self.run_process()
        self.assertEqual(result["code"], "invalid_link")

    def test_successful_preview(self):
        code = (
            'print(\'{"event":"started"}\');'
            'print(\'{"event":"preview","tracks":[{"title":"Test"}]}\')'
        )
        result = self.run_process((sys.executable, ["-c", code]))
        self.assertEqual(result["event"], "preview")

    def test_malformed_output(self):
        result = self.run_process((sys.executable, ["-c", "print('not JSON')"]))
        self.assertEqual(result["code"], "invalid_response")

    def test_nonzero_exit_cannot_report_success(self):
        code = 'print(\'{"event":"preview","tracks":[{}]}\'); raise SystemExit(1)'
        result = self.run_process((sys.executable, ["-c", code]))
        self.assertEqual(result["code"], "invalid_response")

    def test_cancel_stops_child(self):
        result = self.run_process(
            (sys.executable, ["-c", "import time; time.sleep(60)"]), cancel=True
        )
        self.assertEqual(result, {"event": "cancelled"})
