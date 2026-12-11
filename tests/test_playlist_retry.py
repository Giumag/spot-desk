import unittest

from spotdesk.playlist_retry import failed_track, retry_index


class PlaylistRetryTests(unittest.TestCase):
    def setUp(self):
        self.payload = dict(operation="update", root="/music", identity=[1, 2],
                            playlist_url="playlist", state_dir="/state", playlist_name="Mix",
                            layout={"audio_format": "mp3"}, bitrate="auto", ffmpeg="ffmpeg",
                            folder="SpotDesk-fixture", scope_identity=None, selected=[0, 1, 2, 3],
                            tracks=[{}, {}, {}, {}],
                            entries=[dict(url=url, relative=f"SpotDesk-fixture/{url}.mp3",
                                          state="missing", conflict=None)
                                     for url in ("A", "B", "B", "C")])
        self.result = dict(event="error", code="playlist_download_failed", completed=1, skipped=0,
                           failed_index=1, failed_url="B", not_attempted=1, scope_identity=[3, 4])
        self.scope = dict(folder="SpotDesk-fixture", scope_identity=[3, 4])

    def test_only_failed_url_matches_fresh_plan_even_after_reordering(self):
        failure = failed_track(self.payload, self.result, (1, 0))
        self.assertIsNotNone(failure)
        entries = [dict(self.payload["entries"][i]) for i in (3, 2, 0, 1)]
        entries[2]["state"] = "existing"
        plan = dict(self.payload, operation="plan")
        self.assertEqual(retry_index(failure, plan, self.scope, entries), 1)
        self.payload["layout"]["audio_format"] = "flac"
        self.assertIsNone(retry_index(failure, plan, self.scope, entries))

    def test_reject_uncertain_or_inconsistent_terminal(self):
        for changes in ({"code": "playlist_record_failed"}, {"code": "termination_failed"},
                        {"code": "playlist_conflict"}, {"failed_index": 2},
                        {"failed_url": "C"}, {"not_attempted": 0}, {"completed": True},
                        {"scope_identity": None}):
            with self.subTest(changes=changes):
                self.assertIsNone(failed_track(self.payload, dict(self.result, **changes), (1, 0)))
        self.assertIsNone(failed_track(self.payload, self.result, (0, 0)))
        self.payload["scope_identity"] = [5, 6]
        self.assertIsNone(failed_track(self.payload, self.result, (1, 0)))

    def test_changed_scope_path_or_existing_track_disables_retry(self):
        failure = failed_track(self.payload, self.result, (1, 0))
        plan = dict(self.payload, operation="plan")
        entries = [dict(e) for e in self.payload["entries"]]
        self.assertEqual(retry_index(failure, plan, self.scope, entries), 1)
        self.assertIsNone(retry_index(failure, plan, dict(self.scope, scope_identity=[5, 6]), entries))
        self.assertIsNone(retry_index(failure, dict(plan, identity=[4, 5]), self.scope, entries))
        entries[1]["relative"] = "SpotDesk-fixture/new.mp3"
        self.assertIsNone(retry_index(failure, plan, self.scope, entries))
        entries[1]["relative"] = failure["relative"]
        entries[2]["state"] = "conflict"
        self.assertIsNone(retry_index(failure, plan, self.scope, entries))
