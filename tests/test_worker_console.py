"""Native child console policy, tested in a fresh worker-like interpreter."""
import subprocess
import sys
import textwrap
import unittest


class WorkerConsoleTests(unittest.TestCase):
    def test_worker_policy_does_not_change_parent_and_preserves_pipes(self):
        original = subprocess.Popen
        # The child has a real console before installing the policy on
        # Windows. A grandchild must still have no attached console.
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
                assert ctypes.windll.kernel32.GetConsoleCP() != 0
                assert issubclass(configured, original) and configured is not original
                child = [sys.executable, "-c",
                         "import ctypes; "
                         "assert ctypes.windll.kernel32.GetConsoleCP() == 0; "
                         "print('no console')"]
                result = subprocess.run(child, capture_output=True, text=True, check=True,
                                        timeout=20, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
                assert result.stdout.strip() == "no console", result
                # Actual pinned yt-dlp Popen inherits the worker class and
                # preserves its own STARTUPINFO and captured output.
                from yt_dlp.utils import Popen
                assert issubclass(Popen, configured)
                out, err, status = Popen.run(child, stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE, text=True, timeout=20)
                assert status == 0 and out.strip() == "no console", (out, err, status)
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
