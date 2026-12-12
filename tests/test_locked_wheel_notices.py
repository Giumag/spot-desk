import hashlib
from pathlib import Path
import tempfile
import unittest
import zipfile

from tools.collect_locked_wheel_notices import inspect, locked_inputs, LOCKS, approved


class WheelNoticesTests(unittest.TestCase):
    def test_exact_bytes_and_no_executable_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            wheel = root / "fixture.whl"
            text = b"Copyright 2026\r\nLicense text\r\n"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr("example-1.dist-info/licenses/LICENSE", text)
                archive.writestr("example-1.dist-info/sbom/example.spdx", b"SPDXVersion: SPDX-2.3\n")
                archive.writestr("example/module.pyd", b"not code")
                archive.writestr("example/LICENSE.py", b"not a notice")
                archive.writestr("example/NOTICE-binary", b"\x00")
            out = root / "out"
            result = inspect(wheel, out, "fixture")
            self.assertEqual(len(result["notices"]), 2)
            self.assertEqual(result["native_candidates"], ["example/module.pyd"])
            self.assertEqual(len(result["skipped"]), 1)
            first = result["notices"][0]
            self.assertEqual((out / first["file"]).read_bytes(), text)
            self.assertEqual(first["sha256"], hashlib.sha256(text).hexdigest())
            self.assertEqual(len(list(out.rglob("*.txt"))), 2)

    def test_unsafe_archive_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            wheel = root / "fixture.whl"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr("../LICENSE", b"unsafe")
            with self.assertRaises(ValueError):
                inspect(wheel, root / "out", "fixture")
            self.assertFalse((root / "out").exists())

    def test_duplicate_wheel_across_platforms_read_once(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            line = "example==1 --hash=sha256:" + "a" * 64 + "\n"
            for lock in LOCKS:
                (root / lock).write_text(line, encoding="utf-8")
            self.assertEqual(locked_inputs(root), {("example", "1", "a" * 64): list(LOCKS)})
            (root / LOCKS[0]).write_text(line + line, encoding="utf-8")
            with self.assertRaises(ValueError):
                locked_inputs(root)

    def test_download_origin(self):
        approved("https://files.pythonhosted.org/a.whl", "files.pythonhosted.org")
        for url in ("http://files.pythonhosted.org/a.whl",
                    "https://files.pythonhosted.org.evil.example/a.whl",
                    "https://example@files.pythonhosted.org/a.whl",
                    "https://files.pythonhosted.org/a.whl?x=1"):
            with self.assertRaises(ValueError):
                approved(url, "files.pythonhosted.org")


if __name__ == "__main__":
    unittest.main()
