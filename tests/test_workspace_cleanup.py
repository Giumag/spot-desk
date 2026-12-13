"""Native empty-workspace cleanup must never delete unknown entries."""
import os
import tempfile
import unittest

from spotdesk.publication import Destination, cleanup_empty_workspace, create_child_directory


class WorkspaceCleanupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.destination = Destination.capture(temp.name)
        self.job = create_child_directory(self.destination, "spotdesk-probe-fixture")
        self.directories = {name: create_child_directory(self.job, name).identity
                            for name in ("home", "work", "temp")}

    def clean(self, directories=None):
        return cleanup_empty_workspace(self.destination, self.job,
                                       self.directories if directories is None else directories)

    def test_exact_empty_workspace_only(self):
        unrelated = self.destination.root / "spotdesk-probe-unrelated"
        unrelated.mkdir()
        self.assertEqual(self.clean(), os.name == "nt")
        self.assertEqual(self.job.root.exists(), os.name != "nt")
        self.assertTrue(unrelated.is_dir())

    def upstream_layout(self, *, deno=False):
        home = Destination(self.job.root / "home", self.directories["home"])
        spotdl = create_child_directory(home, ".spotdl")
        temp = create_child_directory(spotdl, "temp")
        self.directories.update({"home/.spotdl": spotdl.identity, "home/.spotdl/temp": temp.identity})
        if deno:
            temporary = Destination(self.job.root / "temp", self.directories["temp"])
            cache = create_child_directory(temporary, "deno-cache")
            self.directories["temp/deno-cache"] = cache.identity

    def test_known_nested_empty_workspace(self):
        self.upstream_layout(deno=True)
        self.assertEqual(self.clean(), os.name == "nt")
        self.assertEqual(self.job.root.exists(), os.name != "nt")

    def test_unknown_deno_cache_file_preserves_all(self):
        self.upstream_layout(deno=True)
        unknown = self.job.root / "temp" / "deno-cache" / "unknown"
        unknown.write_bytes(b"sentinel")
        self.assertFalse(self.clean())
        self.assertEqual(unknown.read_bytes(), b"sentinel")
        self.assertTrue(all((self.job.root / name).is_dir() for name in self.directories))

    def test_unknown_nested_empty_directory_is_retained(self):
        self.upstream_layout()
        unknown = self.job.root / "home" / ".spotdl" / "unknown"
        unknown.mkdir()
        self.assertFalse(self.clean())
        self.assertTrue(unknown.is_dir())

    def test_nested_identity_replacement_is_retained(self):
        self.upstream_layout()
        child = self.job.root / "home" / ".spotdl"
        moved = self.destination.root / "original-spotdl"
        child.rename(moved)
        child.mkdir()
        (child / "temp").mkdir()
        self.assertFalse(self.clean())
        self.assertTrue((child / "temp").is_dir())
        self.assertTrue((moved / "temp").is_dir())

    def test_unknown_file_preserves_entire_workspace(self):
        unknown = self.job.root / "home" / "unrecognized.txt"
        unknown.write_bytes(b"sentinel")
        self.assertFalse(self.clean())
        self.assertEqual(unknown.read_bytes(), b"sentinel")
        self.assertTrue(all((self.job.root / name).is_dir() for name in self.directories))

    def test_unknown_empty_directory_is_not_removed(self):
        unknown = self.job.root / "user-created"
        unknown.mkdir()
        self.assertFalse(self.clean())
        self.assertTrue(unknown.is_dir())

    def test_missing_or_invalid_evidence_retains_workspace(self):
        self.assertFalse(cleanup_empty_workspace(self.destination, self.job, None))
        self.assertFalse(self.clean({"home": self.directories["home"]}))
        self.assertFalse(self.clean({"home": (1, 2), "work": (1, 2), "temp": [True, 1]}))
        self.assertTrue(self.job.root.is_dir())

    def test_replaced_job_retained(self):
        moved = self.destination.root / "original"
        self.job.root.rename(moved)
        self.job.root.mkdir()
        self.assertFalse(self.clean({}))
        self.assertTrue(self.job.root.is_dir())
        self.assertTrue(moved.is_dir())

    def test_replaced_child_retained(self):
        child = self.job.root / "work"
        moved = self.destination.root / "original-work"
        child.rename(moved)
        child.mkdir()
        self.assertFalse(self.clean())
        self.assertTrue(child.is_dir())
        self.assertTrue(moved.is_dir())
        self.assertTrue((self.job.root / "home").is_dir())

    def test_redirected_child_retained(self):
        child = self.job.root / "work"
        child.rmdir()
        target = self.destination.root / "user-directory"
        target.mkdir()
        try:
            child.symlink_to(target, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Directory symlink unavailable: {exc}")
        self.assertFalse(self.clean())
        self.assertTrue(child.is_symlink())
        self.assertTrue(target.is_dir())

    @unittest.skipUnless(os.name == "nt", "Windows native handle deletion")
    def test_nonempty_directory_refuses_native_delete(self):
        from spotdesk.windows_publication import remove_empty_directory

        child = Destination(self.job.root / "work", self.directories["work"])
        sentinel = child.root / "late.txt"
        sentinel.write_bytes(b"late")
        with self.assertRaises(OSError):
            remove_empty_directory(child)
        self.assertEqual(sentinel.read_bytes(), b"late")

    @unittest.skipUnless(os.name == "nt", "Windows native handle deletion")
    def test_native_delete_rechecks_replaced_child(self):
        from spotdesk.windows_publication import remove_empty_directory

        child = Destination(self.job.root / "work", self.directories["work"])
        moved = self.destination.root / "old-work"
        child.root.rename(moved)
        child.root.mkdir()
        with self.assertRaises(ValueError):
            remove_empty_directory(child)
        self.assertTrue(child.root.is_dir())
        self.assertTrue(moved.is_dir())


if __name__ == "__main__":
    unittest.main()
