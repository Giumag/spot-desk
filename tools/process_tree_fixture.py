"""Test-only worker and child. No external network or audio access."""
import json
from pathlib import Path
import subprocess
import sys

from spotdesk.process_guard import protect_worker
from spotdesk.publication import Destination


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
    if len(sys.argv) > 1:
        ffmpeg, output = sys.argv[1:]
        path = Path(output)
        job = Destination.capture(path.parent)
        print(json.dumps({"event": "started", "job": str(job.root),
                          "job_identity": job.identity}), flush=True)
        child = subprocess.Popen(
            [ffmpeg, "-nostdin", "-v", "error", "-re", "-f", "lavfi",
             "-i", "sine=frequency=440:sample_rate=44100", "-t", "20",
             "-c:a", "libmp3lame", "-progress", "pipe:1", str(path)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        with child.stdout:
            for line in child.stdout:
                if line.strip() == "progress=continue":
                    print(json.dumps({"event": "stage", "stage": "converting",
                                      "pid": child.pid}), flush=True)
                    break
            for line in child.stdout:
                pass
        raise SystemExit(child.wait())
    # The production worker protocol uses explicit pipes. A Windows child
    # without a console cannot rely on implicitly inherited standard handles.
    with subprocess.Popen([sys.executable, "-c", CHILD],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as child:
        line = child.stdout.readline()
        if not line:
            raise RuntimeError(child.stderr.read().decode(errors="replace"))
        sys.stdout.buffer.write(line)
        sys.stdout.buffer.flush()
        raise SystemExit(child.wait())
