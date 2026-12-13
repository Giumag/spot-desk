import io
import json
import unittest
from unittest.mock import patch

from spotdesk.worker import run_preview

URL = "https://open.spotify.com/track/0123456789ABCDEFGHIJKL"


class PreviewWorkerTests(unittest.TestCase):
    def run_worker(self, url=URL):
        out = io.StringIO()
        status = run_preview(url, out)
        return status, [json.loads(line) for line in out.getvalue().splitlines()]

    @patch("spotdesk.worker.resolve_preview")
    def test_invalid_does_not_contact_backend(self, resolve):
        status, events = self.run_worker("https://example.org")
        self.assertEqual(status, 2)
        self.assertEqual(events[0]["code"], "invalid_link")
        resolve.assert_not_called()

    @patch("spotdesk.worker.resolve_preview")
    def test_preview_preserves_order_and_missing_values(self, resolve):
        resolve.return_value = [
            {"url": URL, "name": "Second in album", "track_number": 2,
             "album_artist": "Various Artists", "disc_count": 2,
             "cover_url": "https://i.scdn.co/image/" + "a" * 40},
            {"url": "", "name": "Unavailable"},
            {"url": URL, "name": "First in album", "track_number": 1,
             "cover_url": "https://i.scdn.co.evil.example/image/" + "a" * 40},
        ]
        status, events = self.run_worker()
        self.assertEqual(status, 0)
        self.assertEqual([e["event"] for e in events], ["started", "preview"])
        tracks = events[1]["tracks"]
        self.assertEqual([t["track_number"] for t in tracks], [2, 1])
        self.assertIsNone(tracks[0]["album"])
        self.assertEqual(tracks[0]["album_artist"], "Various Artists")
        self.assertEqual(tracks[0]["disc_count"], 2)
        self.assertIsNone(tracks[1]["album_artist"])
        self.assertIsNone(tracks[1]["disc_count"])
        self.assertEqual(tracks[0]["cover_url"], "https://i.scdn.co/image/" + "a" * 40)
        self.assertIsNone(tracks[1]["cover_url"])
        self.assertEqual(events[1]["unavailable_returned"], 1)
        resolve.assert_called_once_with(URL)

    @patch("spotdesk.worker.resolve_preview", return_value=[])
    def test_empty_result_is_error(self, resolve):
        status, events = self.run_worker()
        self.assertEqual(status, 1)
        self.assertEqual(events[-1]["code"], "no_tracks")

    @patch("spotdesk.worker.resolve_preview", side_effect=RuntimeError("secret"))
    def test_backend_error_is_structured(self, resolve):
        status, events = self.run_worker()
        self.assertEqual(status, 1)
        self.assertEqual(events[-1]["code"], "metadata_failed")
        self.assertEqual(events[-1]["error_type"], "RuntimeError")
        self.assertNotIn("secret", json.dumps(events))

    @patch("spotdesk.worker.resolve_preview")
    def test_upstream_print_does_not_pollute_events(self, resolve):
        def noisy(url):
            print("upstream diagnostic")
            return [{"url": url, "name": "Track"}]
        resolve.side_effect = noisy
        status, events = self.run_worker()
        self.assertEqual(status, 0)
        self.assertEqual(len(events), 2)
