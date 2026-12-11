import hashlib
import io
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from spotdesk.dependency_archive import download_verified, extract_single_zip


def sha(data):
    return hashlib.sha256(data).hexdigest()


class DependencyArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.archive = self.root / "archive.zip"
        self.target = self.root / "deno"

    def make_zip(self, members):
        with zipfile.ZipFile(self.archive, "w") as archive:
            for name, data in members:
                archive.writestr(name, data)
        data = self.archive.read_bytes()
        return dict(size=len(data), digest=sha(data), member="deno", max_uncompressed=1024)

    def test_extract_and_hash(self):
        pin = self.make_zip([("deno", b"test binary")])
        self.assertEqual(extract_single_zip(self.archive, self.target, **pin), sha(b"test binary"))
        self.assertEqual(self.target.read_bytes(), b"test binary")
        self.assertTrue(self.archive.is_file())

    def test_bad_hash_before_open(self):
        pin = self.make_zip([("deno", b"binary")])
        pin["digest"] = "0" * 64
        with patch("spotdesk.dependency_archive.zipfile.ZipFile") as reader:
            with self.assertRaises(ValueError):
                extract_single_zip(self.archive, self.target, **pin)
            reader.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_traversal_absolute_duplicate_and_extra(self):
        for entries in [[("../deno", b"x")], [("/deno", b"x")],
                        [("deno", b"x"), ("deno", b"y")],
                        [("deno", b"x"), ("other", b"y")]]:
            with self.subTest(entries=entries):
                pin = self.make_zip(entries)
                with self.assertRaises(ValueError):
                    extract_single_zip(self.archive, self.target, **pin)
                self.assertFalse(self.target.exists())

    def test_symlink_and_expansion_limit(self):
        link = zipfile.ZipInfo("deno")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for entries in [[(link, b"elsewhere")], [("deno", b"x" * 1025)]]:
            pin = self.make_zip(entries)
            with self.assertRaises(ValueError):
                extract_single_zip(self.archive, self.target, **pin)
            self.assertFalse(self.target.exists())

    def test_existing_file_preserved(self):
        pin = self.make_zip([("deno", b"new")])
        self.target.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            extract_single_zip(self.archive, self.target, **pin)
        self.assertEqual(self.target.read_bytes(), b"existing")

    def test_cancelled(self):
        pin = self.make_zip([("deno", b"binary")])
        with self.assertRaises(InterruptedError):
            extract_single_zip(self.archive, self.target, **pin, cancelled=lambda: True)
        self.assertFalse(self.target.exists())

    def test_bad_manifest(self):
        pin = self.make_zip([("deno", b"binary")])
        for bad in [{"size": -1}, {"digest": "xyz"}, {"member": "../deno"}]:
            with self.assertRaises(ValueError):
                extract_single_zip(self.archive, self.target, **(pin | bad))

    def download(self, payload, **overrides):
        opener = Mock()
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.geturl.return_value = "https://release-assets.githubusercontent.com/file"
        response.status = 200
        response.headers = {}
        response.read.side_effect = io.BytesIO(payload).read
        opener.open.return_value = response
        with patch("spotdesk.dependency_archive.build_opener", return_value=opener):
            download_verified("https://github.com/example", self.target,
                              **(dict(size=3, digest=sha(b"abc"),
                                      hosts={"github.com", "release-assets.githubusercontent.com"})
                                 | overrides))

    def test_download_size_hash_and_success(self):
        for payload in [b"ab", b"abcd", b"xyz"]:
            with self.assertRaises(ValueError):
                self.download(payload)
            self.assertFalse(self.target.exists())
        counts = []
        self.download(b"abc", progress=counts.append)
        self.assertEqual(counts, [3])
        self.assertEqual(self.target.read_bytes(), b"abc")

    def test_download_cancelled_and_existing_file(self):
        with self.assertRaises(InterruptedError):
            self.download(b"abc", cancelled=lambda: True)
        self.assertFalse(self.target.exists())
        self.target.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.download(b"abc")
        self.assertEqual(self.target.read_bytes(), b"keep")

    def test_timeout_removes_partial(self):
        with patch("spotdesk.dependency_archive._copy_verified", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.download(b"abc")
        self.assertFalse(self.target.exists())

    def test_disallowed_url(self):
        with patch("spotdesk.dependency_archive.build_opener") as opener:
            for url in ["http://github.com/a", "https://evil.example/a",
                        "https://github.com:444/a", "https://user@github.com/a"]:
                with self.assertRaises(ValueError):
                    download_verified(url, self.target, size=3, digest=sha(b"abc"),
                                      hosts={"github.com"})
            opener.assert_not_called()


if __name__ == "__main__":
    unittest.main()
