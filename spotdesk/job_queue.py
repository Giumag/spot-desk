"""In-memory FIFO of confirmed downloads; execution remains in guarded workers."""
from collections import deque
from dataclasses import dataclass
import json


@dataclass(frozen=True, eq=False)
class ConfirmedJob:
    kind: str
    _snapshot: str

    def payload(self):
        """Return a fresh copy; UI changes cannot mutate the confirmation."""
        return json.loads(self._snapshot)


class JobQueue:
    """One active job. An uncertain outcome stops automatic dispatch."""

    def __init__(self):
        self._pending = deque()
        self._active = None
        self._paused = False

    @property
    def active(self):
        return self._active

    @property
    def pending(self):
        return tuple(self._pending)

    @property
    def paused(self):
        return self._paused

    @staticmethod
    def _confirmed(kind, payload):
        if kind not in {"download", "playlist"} or payload.get("authorized") is not True:
            raise ValueError("Download confirmation required")
        if kind == "playlist" and payload.get("operation") != "update":
            raise ValueError("Only confirmed playlist updates can be queued")
        return ConfirmedJob(kind, json.dumps(payload, allow_nan=False))

    def enqueue(self, kind, payload, *, first=False):
        job = self._confirmed(kind, payload)
        if first:
            self._pending.appendleft(job)
        else:
            self._pending.append(job)
        return job

    def enqueue_many(self, kind, payloads):
        """Validate and snapshot the whole selection before modifying the queue."""
        jobs = tuple(self._confirmed(kind, payload) for payload in payloads)
        self._pending.extend(jobs)
        return jobs

    def start_next(self):
        """Claim a job, not permission to bypass destination or plan checks."""
        if self._paused or self._active is not None or not self._pending:
            return None
        self._active = self._pending.popleft()
        return self._active

    def pause(self):
        """Call before requesting cancellation, even if a success arrives late."""
        self._paused = True

    def resume(self):
        if self._active is not None:
            raise RuntimeError("Wait for the active job to settle")
        self._paused = False

    def finish(self, job, outcome):
        if self._active is None or job is not self._active:
            raise ValueError("Unexpected job completion")
        if outcome not in {"completed", "failed", "cancelled", "stale"}:
            raise ValueError("Unknown job outcome")
        if outcome != "completed":
            self.pause()
        self._active = None

    def discard_pending(self):
        """Drop only waiting jobs. Never stop or modify an active worker."""
        self._pending.clear()
