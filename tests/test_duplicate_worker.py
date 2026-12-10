import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from spotdesk.duplicate_worker import run_verification
from spotdesk.duplicates import _file_snapshot
from spotdesk.publication import Destination


class VerificationWorkerTests(unittest.TestCase):
    def test_conflict_verified_and_root_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / "existing.mp3"
            path.write_bytes(b"sentinel")
            destination = Destination.capture(root)
            payload = {"root": str(root), "identity": destination.identity,
                       "relative": path.name, "track": {"url": "invalid"}}
            snapshot = _file_snapshot(path.lstat())
            for verified, code, event in ((None, 1, "error"), ((path, snapshot), 0, "verified")):
                with patch("spotdesk.duplicate_worker.inspect_existing_audio", return_value=verified):
                    output = io.StringIO()
                    self.assertEqual(run_verification(payload, "ffmpeg", output), code)
                    result = json.loads(output.getvalue())
                    self.assertEqual(result["event"], event)
                    if verified:
                        self.assertEqual(result["path"], path.name)
                        self.assertEqual(result["snapshot"], list(snapshot))
            with patch("spotdesk.duplicate_worker.inspect_existing_audio") as verify:
                output = io.StringIO()
                invalid = dict(payload, identity=(0, 0))
                self.assertEqual(run_verification(invalid, "ffmpeg", output), 1)
                self.assertEqual(json.loads(output.getvalue())["code"], "verification_failed")
                verify.assert_not_called()
            self.assertEqual(path.read_bytes(), b"sentinel")
            self.assertEqual(list(root.iterdir()), [path])
