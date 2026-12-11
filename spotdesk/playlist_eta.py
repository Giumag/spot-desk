"""Conservative playlist ETA from measured, completed track operations."""
from math import ceil, isfinite
from statistics import median


class PlaylistETA:
    """An estimate, never a progress counter or permission to write files."""

    def __init__(self, payload):
        seen = set()
        self._tracks = []
        for index in sorted(payload["selected"]):
            entry = payload["entries"][index]
            if entry["url"] in seen:
                continue
            seen.add(entry["url"])
            self._tracks.append((index, entry["state"], payload["tracks"][index].get("duration")))
        self._samples = {"missing": [], "existing": []}
        self._position = 0
        self._started = None
        self._counts = (0, 0)
        self._last_event = None
        self._valid = True

    def observe(self, index, counts, now):
        """Observe the worker's paired start/finished counters for each unique URL."""
        if not self._valid:
            return
        if (self._position >= len(self._tracks) or not isfinite(now)
                or self._last_event is not None and now < self._last_event):
            self._valid = False
            return
        self._last_event = now
        expected, state, duration = self._tracks[self._position]
        if type(index) is not int or index != expected or state not in self._samples:
            self._valid = False
            return
        if self._started is None:
            if counts != self._counts:
                self._valid = False
            else:
                self._started = now
            return
        elapsed = now - self._started
        previous = self._counts
        target = (previous[0] + int(state == "missing"),
                  previous[1] + int(state == "existing"))
        if counts != target or not isfinite(elapsed) or elapsed <= 0:
            self._valid = False
            return
        self._samples[state].append((elapsed, duration))
        self._position += 1
        self._counts = counts
        self._started = None

    def remaining(self, now):
        """Return estimated seconds, or None without comparable stable evidence."""
        if (not self._valid or not isfinite(now)
                or self._last_event is not None and now < self._last_event):
            return None
        remaining = self._tracks[self._position:]
        if not remaining:
            return None
        seconds = 0.0
        for state in ("missing", "existing"):
            waiting = [duration for _, kind, duration in remaining if kind == state]
            if not waiting:
                continue
            # Keep recent samples only; fast verification is not a download sample.
            samples = self._samples[state][-5:]
            if len(samples) < 3:
                return None
            times = [elapsed for elapsed, _ in samples]
            if max(times) > 2 * min(times):
                return None
            if state == "missing":
                durations = waiting + [duration for _, duration in samples]
                if (any(type(d) not in (int, float) or d <= 0
                        or type(d) is float and not isfinite(d) for d in durations)
                        or max(durations) > 2 * min(durations)):
                    return None
            typical = median(times)
            seconds += typical * len(waiting)
            if self._started is not None and remaining[0][1] == state:
                elapsed = now - self._started
                if elapsed < 0 or elapsed >= typical:
                    return None
                seconds -= elapsed
        if not isfinite(seconds) or seconds <= 0:
            return None
        return ceil(seconds)
