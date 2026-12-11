import unittest

from spotdesk.playlist_eta import PlaylistETA


def make_eta(states, durations=None, *, duplicate=False):
    tracks = [{"duration": duration} for duration in (durations or [120] * len(states))]
    entries = [{"url": str(i), "state": state} for i, state in enumerate(states)]
    if duplicate:
        entries.append(dict(entries[0]))
        tracks.append(dict(tracks[0]))
    return PlaylistETA(dict(entries=entries, tracks=tracks, selected=list(range(len(entries)))))


def sample(eta, index, before, state, start, elapsed):
    eta.observe(index, before, start)
    after = (before[0] + int(state == "missing"), before[1] + int(state == "existing"))
    eta.observe(index, after, start + elapsed)
    return after


class PlaylistETATests(unittest.TestCase):
    def test_requires_three_stable_samples_and_expires_on_completion(self):
        eta = make_eta(["missing"] * 5, duplicate=True)
        counts = (0, 0)
        for i in range(3):
            counts = sample(eta, i, counts, "missing", i * 20, 10)
            self.assertEqual(eta.remaining(i * 20 + 10), 20 if i == 2 else None)
        eta.observe(3, counts, 60)
        self.assertEqual(eta.remaining(64), 16)
        self.assertIsNone(eta.remaining(70))
        eta.observe(3, (4, 0), 71)
        sample(eta, 4, (4, 0), "missing", 80, 10)
        self.assertIsNone(eta.remaining(90))

    def test_skips_cannot_supply_download_samples(self):
        eta = make_eta(["existing"] * 3 + ["missing"] * 4)
        counts = (0, 0)
        for i in range(3):
            counts = sample(eta, i, counts, "existing", i * 2, 1)
        self.assertIsNone(eta.remaining(6))
        for i in range(3, 6):
            counts = sample(eta, i, counts, "missing", i * 20, 10)
        self.assertEqual(eta.remaining(110), 10)

    def test_remaining_skips_need_separate_evidence(self):
        eta = make_eta(["missing"] * 3 + ["existing"] * 4)
        counts = (0, 0)
        for i in range(3):
            counts = sample(eta, i, counts, "missing", i * 20, 10)
        self.assertIsNone(eta.remaining(50))
        for i in range(3, 6):
            counts = sample(eta, i, counts, "existing", i * 20, 1)
        self.assertEqual(eta.remaining(101), 1)

    def test_high_variance_or_unknown_or_dissimilar_duration_hides_eta(self):
        for times, durations in (
            ([10, 10, 25], [120] * 4),
            ([10, 10, 10], [120, 120, 120, None]),
            ([10, 10, 10], [120, 120, 120, 500]),
        ):
            with self.subTest(times=times, durations=durations):
                eta = make_eta(["missing"] * 4, durations)
                counts = (0, 0)
                for i, elapsed in enumerate(times):
                    counts = sample(eta, i, counts, "missing", i * 30, elapsed)
                self.assertIsNone(eta.remaining(90))

    def test_invalid_or_nonmonotonic_events_do_not_produce_estimate(self):
        for index, counts, end in [(1, (1, 0), 10), (0, (0, 1), 10), (0, (1, 0), 0)]:
            eta = make_eta(["missing"] * 5)
            eta.observe(0, (0, 0), 1)
            eta.observe(index, counts, end)
            for i in range(1, 4):
                sample(eta, i, (i, 0), "missing", i * 20, 10)
            self.assertIsNone(eta.remaining(70))
