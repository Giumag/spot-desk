"""Exercise runtime staging without any real system DLLs."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools.stage_windows_runtime import EXCLUDED, inventory, stage


class RuntimeStageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.destination = self.root / "staged"
        self.expected = {}
        for i, relative in enumerate(EXCLUDED):
            data = f"synthetic runtime {i}".encode()
            self.write(relative, data)
            self.expected[relative] = hashlib.sha256(data).hexdigest()
        self.write("SpotDeskProbe.exe", b"fixture")
        self.write("_internal/pyside6/Qt6Core.dll", b"retain")
        self.write("_internal/notice.txt", b"retain notice")
        (self.source / "empty").mkdir()

    def write(self, relative, data):
        file = self.source / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        return file

    def test_exact_exclusion(self):
        before = inventory(self.source)
        result = stage(self.source, self.destination, self.expected)
        self.assertEqual(inventory(self.source), before)
        self.assertEqual(inventory(self.destination), result)
        self.assertEqual(result, {key: value for key, value in before.items()
                                  if key not in self.expected})
        self.assertTrue((self.destination / "empty").is_dir())

    def test_missing_runtime(self):
        (self.source / next(iter(self.expected))).unlink()
        with self.assertRaisesRegex(ValueError, "missing="):
            stage(self.source, self.destination, self.expected)
        self.assertFalse(self.destination.exists())

    def test_changed_runtime(self):
        self.write(next(iter(self.expected)), b"changed")
        with self.assertRaisesRegex(ValueError, "changed="):
            stage(self.source, self.destination, self.expected)
        self.assertFalse(self.destination.exists())

    def test_unknown_renamed_runtime(self):
        self.write("_internal/rapidfuzz.libs/msvcp140-unknown.dll", b"extra")
        with self.assertRaisesRegex(ValueError, "extra="):
            stage(self.source, self.destination, self.expected)
        self.assertFalse(self.destination.exists())

    def test_unexpected_ucrt(self):
        self.write("_internal/ucrtbase.dll", b"extra")
        with self.assertRaisesRegex(ValueError, "extra="):
            stage(self.source, self.destination, self.expected)
        self.assertFalse(self.destination.exists())

    def test_existing_destination_preserved(self):
        self.destination.mkdir()
        sentinel = self.destination / "sentinel"
        sentinel.write_bytes(b"untouched")
        with self.assertRaises(FileExistsError):
            stage(self.source, self.destination, self.expected)
        self.assertEqual(list(self.destination.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"untouched")

    def test_nested_destination_refused(self):
        nested = self.source / "staged"
        with self.assertRaisesRegex(ValueError, "separate"):
            stage(self.source, nested, self.expected)
        self.assertFalse(nested.exists())

    def test_redirected_file_refused(self):
        target = self.root / "outside"
        target.write_bytes(b"outside")
        link = self.source / "redirect"
        try:
            link.symlink_to(target)
        except OSError as exc:
            self.skipTest(f"Symlink not available: {exc}")
        with self.assertRaisesRegex(ValueError, "Redirected"):
            stage(self.source, self.destination, self.expected)
        self.assertFalse(self.destination.exists())
        self.assertEqual(target.read_bytes(), b"outside")

    def test_reviewed_hash_format(self):
        self.assertEqual(len(EXCLUDED), 10)
        for digest in EXCLUDED.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
