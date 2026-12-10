"""Test-only worker and child. No external network or audio access."""
import subprocess
import sys

from spotdesk.process_guard import protect_worker


CHILD = """
import os
import socket
import time
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    print(os.getpid(), sock.getsockname()[1], flush=True)
    time.sleep(20)
"""


if __name__ == "__main__":
    protect_worker()
    child = subprocess.Popen([sys.executable, "-c", CHILD])
    raise SystemExit(child.wait())
