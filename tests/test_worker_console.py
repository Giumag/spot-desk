"""Native child console policy, tested in a fresh worker-like interpreter."""
import subprocess
import sys
import textwrap
import unittest


class WorkerConsoleTests(unittest.TestCase):
    def test_worker_policy_does_not_change_parent_and_preserves_pipes(self):
        original = subprocess.Popen
        # The child has a real console before installing the policy on
        # Windows. A grandchild must not open a visible console window.
        flags = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
        script = textwrap.dedent("""
            import subprocess
            import sys
            from spotdesk.process_guard import configure_worker_subprocesses

            original = subprocess.Popen
            configure_worker_subprocesses()
            configured = subprocess.Popen
            configure_worker_subprocesses()
            assert configured is subprocess.Popen
            if sys.platform == "win32":
                import ctypes
                import _winapi
                assert ctypes.windll.kernel32.GetConsoleCP() != 0
                assert issubclass(configured, original) and configured is not original
                # A headless console can still have a code page. Verify the
                # real CreateProcess flag and check the HWND for visibility.
                native = _winapi.CreateProcess
                observed = []
                def record(*args, **kwargs):
                    observed.append(args[5])
                    return native(*args, **kwargs)
                _winapi.CreateProcess = record
                child = [sys.executable, "-c",
                         "import ctypes; from ctypes import wintypes; "
                         "get = ctypes.windll.kernel32.GetConsoleWindow; "
                         "get.restype = wintypes.HWND; "
                         "visible = ctypes.windll.user32.IsWindowVisible; "
                         "visible.argtypes = [wintypes.HWND]; "
                         "visible.restype = wintypes.BOOL; "
                         "hwnd = get(); assert not hwnd or not visible(hwnd); "
                         "print('no visible console')"]
                result = subprocess.run(child, capture_output=True, text=True,
                                        timeout=20, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
                assert result.returncode == 0, (result.stdout, result.stderr)
                assert result.stdout.strip() == "no visible console", result
                assert observed[-1] & subprocess.CREATE_NO_WINDOW
                assert observed[-1] & subprocess.CREATE_NEW_PROCESS_GROUP
                # Actual pinned yt-dlp Popen inherits the worker class and
                # preserves its own STARTUPINFO and captured output.
                from yt_dlp.utils import Popen
                assert issubclass(Popen, configured)
                out, err, status = Popen.run(child, stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE, text=True, timeout=20)
                assert status == 0 and out.strip() == "no visible console", (out, err, status)
                assert observed[-1] & subprocess.CREATE_NO_WINDOW
                _winapi.CreateProcess = native
            else:
                assert configured is original
                result = subprocess.run([sys.executable, "-c", "print('pipes')"],
                                        capture_output=True, text=True, check=True, timeout=20)
                assert result.stdout.strip() == "pipes"
            print("worker console policy verified")
        """)
        result = subprocess.run([sys.executable, "-c", script], creationflags=flags,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("worker console policy verified", result.stdout)
        self.assertIs(subprocess.Popen, original)


if __name__ == "__main__":
    unittest.main()
