from pathlib import Path
import tempfile
import unittest

from spotdesk.publication import Destination, _file_snapshot
from spotdesk.result_file import confirmed_result, playlist_result


class ResultFileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.destination = Destination.capture(self.root)
        self.relative = Path("Album", "Song.mp3")
        self.path = self.root / self.relative
        self.path.parent.mkdir()
        self.path.write_bytes(b"confirmed")
        self.snapshot = _file_snapshot(self.path.lstat())

    def reference(self):
        return confirmed_result(self.destination, self.relative, self.relative, self.snapshot)

    def test_changed_result_refused(self):
        ref = self.reference()
        self.assertEqual(ref.checked_path(), self.path)
        self.path.write_bytes(b"replacement content")
        self.assertIsNone(ref.checked_path())

    def test_missing_and_wrong_plan_refused(self):
        ref = self.reference()
        self.assertIsNone(confirmed_result(self.destination, "Other.mp3", self.relative, self.snapshot))
        self.assertIsNone(confirmed_result(self.destination, self.path, self.path, self.snapshot))
        self.assertIsNone(confirmed_result(self.destination, "../Song.mp3", "../Song.mp3",
                                           self.snapshot, published=True))
        self.path.unlink()
        self.assertIsNone(ref.checked_path())

    def test_replaced_directory_refused(self):
        ref = self.reference()
        self.path.parent.rename(self.root / "OldAlbum")
        self.path.parent.mkdir()
        self.path.write_bytes(b"confirmed")
        self.assertIsNone(ref.checked_path())

    def test_published_reference_rejects_wrong_identity(self):
        snapshot = list(self.snapshot)
        snapshot[1] += 1
        self.assertIsNone(confirmed_result(self.destination, self.relative, self.relative,
                                           snapshot, published=True))
        self.assertIsNotNone(confirmed_result(self.destination, self.relative, self.relative,
                                              self.snapshot, published=True))

    def test_playlist_evidence_must_match_confirmed_plan(self):
        payload = dict(root=str(self.root), identity=list(self.destination.identity),
                       entries=[dict(relative=self.relative.as_posix())])
        evidence = dict(relative=self.relative.as_posix(), snapshot=list(self.snapshot))
        self.assertEqual(playlist_result(payload, 0, evidence).checked_path(), self.path)
        self.assertIsNone(playlist_result(payload, 0, dict(evidence, relative="Other.mp3")))
        self.assertIsNone(playlist_result(payload, 1, evidence))
        self.assertIsNone(playlist_result(payload, -1, evidence))
        self.assertIsNone(playlist_result(payload, True, evidence))
        self.assertIsNone(playlist_result(payload, 0, None))
