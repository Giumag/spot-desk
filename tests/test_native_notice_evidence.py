import io
from pathlib import Path
import tarfile
import tempfile
import unittest

from tools.collect_native_notice_evidence import tar_members, read_member, save_notice, validate_url


class NativeNoticeTests(unittest.TestCase):
    def archive(self, path, data):
        file = io.BytesIO()
        with tarfile.open(fileobj=file, mode="w") as archive:
            item = tarfile.TarInfo(path)
            item.size = len(data)
            archive.addfile(item, io.BytesIO(data))
        file.seek(0)
        return tarfile.open(fileobj=file, mode="r:")

    def test_exact_notice_bytes(self):
        data = b"Copyright 2026\r\n"
        with self.archive("./LICENSE", data) as archive, tempfile.TemporaryDirectory() as work:
            name, member = next(tar_members(archive))
            self.assertEqual(name, "LICENSE")
            out = Path(work)
            row = save_notice(out, "fixture", 0, name, read_member(archive, member, 100))
            self.assertEqual((out / row["file"]).read_bytes(), data)

    def test_traversal_refused(self):
        with self.archive("../LICENSE", b"unsafe") as archive:
            with self.assertRaises(ValueError):
                list(tar_members(archive))

    def test_nontext_refused(self):
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaises(UnicodeError):
                save_notice(Path(work), "fixture", 0, "LICENSE", b"\x00")
            self.assertFalse(list(Path(work).iterdir()))

    def test_origins(self):
        validate_url("https://static.crates.io/crates/a/a-1.0.crate", {"static.crates.io"})
        for url in ("http://static.crates.io/crates/a", "https://static.crates.io.evil.example/a",
                    "https://evil@static.crates.io/a"):
            with self.assertRaises(ValueError):
                validate_url(url, {"static.crates.io"})
