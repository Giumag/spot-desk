"""Offline tests for the CI maintenance decisions."""
import unittest
from tools.ci_maintenance import eligible_job, obsolete, REASON


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.job = {"conclusion": "cancelled", "status": "completed", "runner_id": None,
                    "runner_name": None, "steps": [], "labels": ["macos-15"]}
        self.annotation = [{"annotation_level": "failure", "message": REASON + "."}]

    def test_explicit_runner_failure_only(self):
        self.assertTrue(eligible_job(self.job, self.annotation))
        self.assertFalse(eligible_job(self.job, []))
        self.assertFalse(eligible_job(self.job, [{"annotation_level": "failure",
                                                "message": "The operation was canceled."}]))
        self.assertFalse(eligible_job(self.job, self.annotation + [
            {"annotation_level": "failure", "message": "Unrelated failure"}]))

    def test_never_retry_executed_or_failed_job(self):
        for change in ({"steps": [{"name": "Set up job"}]}, {"runner_id": 1},
                       {"runner_name": "hosted"}, {"conclusion": "failure"},
                       {"labels": ["windows-2022"]}, {"status": "queued"}):
            self.assertFalse(eligible_job(self.job | change, self.annotation))

    def test_obsolete_only_if_current_replacement_exists(self):
        repo = "Giumag/spot-desk"
        old = {"head_repository": {"full_name": repo}, "head_branch": "main",
               "path": ".github/workflows/checks.yml", "event": "push",
               "status": "queued", "head_sha": "old", "workflow_id": 1, "id": 10}
        new = old | {"id": 11, "head_sha": "new", "status": "completed",
                     "conclusion": "success"}
        self.assertTrue(obsolete(old, [new], "new", repo))
        for replacement in (new | {"workflow_id": 2}, new | {"head_branch": "probe/native-security"},
                            new | {"conclusion": "failure"}, new | {"id": 9}):
            self.assertFalse(obsolete(old, [replacement], "new", repo))
        self.assertFalse(obsolete(old, [], "new", repo))
        self.assertFalse(obsolete(old, [new], "old", repo))
        self.assertFalse(obsolete(old | {"status": "completed"}, [new], "new", repo))


if __name__ == "__main__":
    unittest.main()
