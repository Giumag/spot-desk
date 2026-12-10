import unittest
from dataclasses import FrozenInstanceError

from spotdesk.job_queue import JobQueue


class JobQueueTests(unittest.TestCase):
    def setUp(self):
        self.queue = JobQueue()

    def enqueue(self, title="A"):
        return self.queue.enqueue("download", {"authorized": True, "title": title})

    def test_fifo_and_single_active(self):
        first = self.enqueue()
        second = self.enqueue("B")
        self.assertIs(self.queue.start_next(), first)
        self.assertIsNone(self.queue.start_next())
        third = self.enqueue("C")
        self.assertEqual(self.queue.pending, (second, third))
        self.queue.finish(first, "completed")
        self.assertIs(self.queue.start_next(), second)
        self.queue.finish(second, "completed")
        self.assertIs(self.queue.start_next(), third)
        self.queue.finish(third, "completed")
        self.assertIsNone(self.queue.start_next())

    def test_batch_is_atomic_and_immutable(self):
        existing = self.enqueue()
        payloads = [{"authorized": True, "title": "B"}, {"authorized": True, "title": "C"}]
        with self.assertRaises(ValueError):
            self.queue.enqueue_many("download", [payloads[0], {"authorized": False}])
        self.assertEqual(self.queue.pending, (existing,))
        with self.assertRaises(TypeError):
            self.queue.enqueue_many("download", [payloads[0], {"authorized": True, "value": object()}])
        self.assertEqual(self.queue.pending, (existing,))
        jobs = self.queue.enqueue_many("download", payloads)
        payloads[0]["title"] = "changed"
        self.assertEqual(self.queue.pending, (existing, *jobs))
        self.assertEqual([job.payload()["title"] for job in jobs], ["B", "C"])

    def test_explicit_retry_can_precede_waiting_jobs(self):
        failed = self.enqueue()
        waiting = self.enqueue("B")
        self.queue.start_next()
        self.queue.finish(failed, "failed")
        retry = self.queue.enqueue("download", failed.payload(), first=True)
        self.assertIsNot(retry, failed)
        self.assertEqual(self.queue.pending, (retry, waiting))
        self.assertIsNone(self.queue.start_next())
        self.queue.resume()
        self.assertIs(self.queue.start_next(), retry)

    def test_confirmation_is_immutable(self):
        payload = {"authorized": True, "operation": "update", "selected": [0],
                   "layout": {"audio_format": "flac"}, "identity": [1, 2]}
        job = self.queue.enqueue("playlist", payload)
        payload["selected"].append(1)
        payload["layout"]["audio_format"] = "mp3"
        payload["identity"][0] = 9
        copy = job.payload()
        copy["selected"].clear()
        self.assertEqual(job.payload()["selected"], [0])
        self.assertEqual(job.payload()["layout"]["audio_format"], "flac")
        self.assertEqual(job.payload()["identity"], [1, 2])
        with self.assertRaises(FrozenInstanceError):
            job.kind = "download"

    def test_reject_unconfirmed_and_non_download(self):
        for kind, payload in [("download", {}), ("download", {"authorized": 1}),
                              ("verify", {"authorized": True}),
                              ("playlist", {"authorized": True, "operation": "export"})]:
            with self.subTest(kind=kind, payload=payload), self.assertRaises(ValueError):
                self.queue.enqueue(kind, payload)
        self.assertEqual(self.queue.pending, ())

    def test_cancel_before_terminal_latches_pause_even_on_late_success(self):
        first = self.enqueue()
        second = self.enqueue("B")
        self.queue.start_next()
        self.queue.pause()
        with self.assertRaises(RuntimeError):
            self.queue.resume()
        self.queue.finish(first, "completed")
        self.assertTrue(self.queue.paused)
        self.assertIsNone(self.queue.start_next())
        self.queue.resume()
        self.assertIs(self.queue.start_next(), second)

    def test_failure_cancel_or_stale_never_dispatch_next_automatically(self):
        for outcome in ("failed", "cancelled", "stale"):
            with self.subTest(outcome=outcome):
                queue = JobQueue()
                first = queue.enqueue("download", {"authorized": True})
                second = queue.enqueue("download", {"authorized": True})
                queue.start_next()
                queue.finish(first, outcome)
                self.assertIsNone(queue.active)
                self.assertTrue(queue.paused)
                self.assertEqual(queue.pending, (second,))
                self.assertIsNone(queue.start_next())

    def test_stale_terminal_cannot_finish_another_job(self):
        first = self.enqueue()
        second = self.enqueue()
        self.queue.start_next()
        self.queue.finish(first, "completed")
        self.queue.start_next()
        with self.assertRaises(ValueError):
            self.queue.finish(first, "completed")
        with self.assertRaises(ValueError):
            self.queue.finish(second, "unknown")
        self.assertIs(self.queue.active, second)

    def test_discard_pending_keeps_active(self):
        first = self.enqueue()
        self.enqueue("B")
        self.queue.start_next()
        self.queue.discard_pending()
        self.assertIs(self.queue.active, first)
        self.assertEqual(self.queue.pending, ())
        self.queue.finish(first, "completed")
        self.assertIsNone(self.queue.start_next())


if __name__ == "__main__":
    unittest.main()
