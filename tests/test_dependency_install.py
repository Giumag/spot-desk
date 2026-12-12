import hashlib
from pathlib import Path
import stat
import tempfile
from threading import Barrier, Thread
import unittest
from unittest.mock import patch
import zipfile

from spotdesk.dependency_install import Asset, Binary, find_installed, install


def sha(data):
    return hashlib.sha256(data).hexdigest()


class InstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "dependencies"
        self.root.mkdir()
        self.archive = Path(temporary.name) / "fixture.zip"
        self.data = {name: ("synthetic " + name).encode()
                     for name in ("ffmpeg", "ffprobe", "deno")}
        self.hosts = {"example.invalid"}
        self.version = "fixture-v1"
        self.assets = self.make_assets()
        self.calls = 0

    def make_assets(self, extra=()):
        with zipfile.ZipFile(self.archive, "w") as archive:
            for name, data in self.data.items():
                archive.writestr("bin/" + name, data)
            for name, data in extra:
                archive.writestr(name, data)
        data = self.archive.read_bytes()
        binaries = tuple(Binary("bin/" + name, name, len(content), sha(content))
                         for name, content in self.data.items())
        return (Asset("https://example.invalid/fixture.zip", len(data), sha(data), binaries),)

    def fake_download(self, url, target, *, size, digest, hosts, cancelled, progress):
        self.calls += 1
        if cancelled():
            raise InterruptedError
        with target.open("xb") as stream:
            stream.write(self.archive.read_bytes())
        progress(size)

    def install(self, **kwargs):
        with patch("spotdesk.dependency_install.download_verified", side_effect=self.fake_download):
            return install(self.root, self.version, self.assets, self.hosts, **kwargs)

    def find(self):
        return find_installed(self.root, self.version, self.assets, self.hosts)

    def test_install_reuse_and_progress(self):
        progress = []
        path = self.install(progress=lambda got, total: progress.append((got, total)))
        self.assertEqual(self.find(), path)
        self.assertEqual(self.install(), path)
        self.assertEqual(self.calls, 1)
        self.assertEqual(progress, [(self.assets[0].size, self.assets[0].size)])
        self.assertEqual({entry.name for entry in path.iterdir()}, set(self.data) | {".ready"})

    def test_pinned_local_archive_and_vendor_transfer(self):
        asset = self.assets[0]
        original = self.archive.read_bytes()
        self.assets = (
            Asset(None, asset.size, asset.digest, asset.binaries[:2], self.archive),
            Asset(asset.url, asset.size, asset.digest, asset.binaries[2:]),
        )
        progress = []
        path = self.install(progress=lambda got, total: progress.append((got, total)))
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.find(), path)
        self.assertEqual(self.install(), path)
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.archive.read_bytes(), original)
        self.assertEqual(progress[-1], (asset.size * 2, asset.size * 2))
        self.assertEqual({entry.name for entry in path.iterdir()}, set(self.data) | {".ready"})

    def test_pinned_local_archive_rejects_changed_bytes(self):
        asset = self.assets[0]
        self.assets = (Asset(None, asset.size, asset.digest, asset.binaries, self.archive),)
        changed = b"x" * asset.size
        self.archive.write_bytes(changed)
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(self.calls, 0)
        self.assertEqual(self.archive.read_bytes(), changed)
        self.assertIsNone(self.find())
        self.assertFalse(any(self.root.glob("*/.ready")))

    def test_local_archive_requires_absolute_path_and_no_url(self):
        asset = self.assets[0]
        for local in (Asset(asset.url, asset.size, asset.digest, asset.binaries, self.archive),
                      Asset(None, asset.size, asset.digest, asset.binaries, Path("relative.zip"))):
            self.assets = (local,)
            with self.assertRaises(ValueError):
                self.install()
        self.assertEqual(self.calls, 0)

    def test_corruption_creates_new_generation_and_preserves_old(self):
        first = self.install()
        (first / "deno").write_bytes(b"corrupt")
        self.assertIsNone(self.find())
        second = self.install()
        self.assertNotEqual(first, second)
        self.assertEqual((first / "deno").read_bytes(), b"corrupt")
        self.assertEqual(self.find(), second)

    def test_uncommitted_and_unrelated_preserved(self):
        partial = self.root / (self.version + "-" + "0" * 32)
        partial.mkdir()
        (partial / "deno").write_bytes(b"partial")
        unrelated = self.root / "user-file"
        unrelated.write_bytes(b"keep")
        self.assertIsNone(self.find())
        self.install()
        self.assertEqual((partial / "deno").read_bytes(), b"partial")
        self.assertEqual(unrelated.read_bytes(), b"keep")

    def test_cancel_during_download_leaves_no_ready_generation(self):
        cancelled = False
        def progress(got, total):
            nonlocal cancelled
            cancelled = True
        with self.assertRaises(InterruptedError):
            self.install(cancelled=lambda: cancelled, progress=progress)
        self.assertIsNone(self.find())
        self.assertFalse(any(self.root.glob("*/.ready")))
        self.assertIsNotNone(self.install())

    def test_hash_mismatch_never_commits(self):
        self.archive.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.install()
        self.assertIsNone(self.find())

    def test_reject_unsafe_zip_even_with_pinned_hash(self):
        link = zipfile.ZipInfo("other")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for extra in [[("../outside", b"x")], [("BIN/deno", b"x")], [(link, b"x")]]:
            self.assets = self.make_assets(extra)
            with self.assertRaises(ValueError):
                self.install()
            self.assertIsNone(self.find())
        self.assertFalse((self.root.parent / "outside").exists())

    def test_safe_extra_member_is_not_extracted(self):
        self.assets = self.make_assets([("docs/LICENSE", b"notice")])
        path = self.install()
        self.assertFalse((path / "docs").exists())

    def test_unexpected_content_and_hardlink_rejected(self):
        path = self.install()
        (path / "unknown").write_bytes(b"keep")
        self.assertIsNone(self.find())
        (path / "unknown").unlink()
        external = self.root / "copy"
        try:
            external.hardlink_to(path / "deno")
        except OSError:
            self.skipTest("Hard links unavailable")
        self.assertIsNone(self.find())
        self.assertTrue(external.exists())

    def test_invalid_manifest(self):
        asset = self.assets[0]
        self.assets = (Asset(asset.url, asset.size, asset.digest, asset.binaries[:2]),)
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(self.calls, 0)

    def test_concurrent_generations_do_not_overwrite(self):
        barrier = Barrier(2)
        paths = []
        errors = []
        def download(*args, **kwargs):
            barrier.wait(timeout=10)
            self.fake_download(*args, **kwargs)
        def run():
            try:
                paths.append(install(self.root, self.version, self.assets, self.hosts))
            except Exception as exc:
                errors.append(exc)
        with patch("spotdesk.dependency_install.download_verified", side_effect=download):
            threads = [Thread(target=run) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(15)
            self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual(len(set(paths)), 2)
        self.assertIn(self.find(), paths)
        for path in paths:
            self.assertTrue((path / ".ready").is_file())


if __name__ == "__main__":
    unittest.main()
