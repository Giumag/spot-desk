import os
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import patch

from spotdesk.dependency_install import _validate
from spotdesk.dependency_manifest import HOSTS, VERSION, native_assets
from spotdesk.dependency_runtime import ENV, activate, downloader_options, managed_ffmpeg, prepare_root, validate_runtime


class ManagedDependencyTests(unittest.TestCase):
    def test_exact_native_pins(self):
        for system, arch, total in (("win32", "AMD64", 163827521), ("darwin", "arm64", 96894732)):
            assets = native_assets(system, arch)
            _validate(assets, HOSTS)
            self.assertEqual(sum(asset.size for asset in assets), total)
            self.assertEqual(len([binary for asset in assets for binary in asset.binaries]), 3)
        for system, arch in (("win32", "arm64"), ("darwin", "x86_64"), ("linux", "amd64")):
            with self.assertRaises(ValueError):
                native_assets(system, arch)

    def test_owner_native_pin_does_not_fall_back_to_vendor_ffmpeg(self):
        from spotdesk import dependency_manifest as manifest

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / "ffmpeg-owner.zip"
            archive.write_bytes(b"fixture")
            pin = {"platform": ["win32", "amd64"], "size": 7, "digest": "a" * 64,
                   "binaries": [{"member": name, "name": name, "size": 1, "digest": "b" * 64}
                                for name in ("ffmpeg.exe", "ffprobe.exe")]}
            with patch.object(manifest, "OWNER_RUNTIME", pin), patch.object(
                    manifest, "__file__", str(root / "dependency_manifest.py")):
                assets = native_assets("win32", "AMD64")
                _validate(assets, HOSTS)
                self.assertEqual(len(assets), 2)
                self.assertEqual(assets[0].archive, archive.resolve())
                self.assertIsNone(assets[0].url)
                self.assertEqual(assets[1], manifest.WINDOWS[-1])
                with self.assertRaises(ValueError):
                    native_assets("darwin", "arm64")
                archive.unlink()
                with self.assertRaises(FileNotFoundError):
                    native_assets("win32", "amd64")

    def test_private_root(self):
        with tempfile.TemporaryDirectory() as folder:
            root = prepare_root(folder)
            self.assertEqual(root, Path(folder).resolve() / "SpotDesk" / "dependencies")
            self.assertEqual(prepare_root(folder), root)

    def test_activation_disables_deno_node_shim_without_global_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder).resolve()
            original_path = os.environ.get("PATH")
            with patch.dict(os.environ, {"DENO_DISABLE_NODE_SHIM": "0"}):
                activate(directory)
                self.assertEqual(os.environ["DENO_DISABLE_NODE_SHIM"], "1")
                self.assertEqual(os.environ[ENV], str(directory))
                self.assertEqual(os.environ["PATH"].split(os.pathsep)[0], str(directory))
            self.assertEqual(os.environ.get("PATH"), original_path)

    def test_explicit_development_mode(self):
        with patch.dict(os.environ, {ENV: ""}):
            self.assertIsNone(managed_ffmpeg())
            self.assertIsNone(validate_runtime("ffmpeg"))
            self.assertEqual(downloader_options(), {})

    def test_no_fallback_to_path_in_managed_mode(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder).resolve() / (VERSION + "-" + "a" * 32)
            with patch.dict(os.environ, {ENV: str(directory)}):
                with self.assertRaises(ValueError):
                    validate_runtime("ffmpeg")
                self.assertEqual(Path(managed_ffmpeg()).parent, directory)
                self.assertIn(str(directory), downloader_options()["yt_dlp_args"])

    def test_managed_ytdlp_disk_cache_disabled(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {ENV: str(Path(folder).resolve())}):
                args = shlex.split(downloader_options()["yt_dlp_args"])
                self.assertIn("--no-cache-dir", args)
                self.assertNotIn("--rm-cache-dir", args)

    def test_invalid_generation_refused(self):
        with patch.dict(os.environ, {ENV: "relative"}):
            with self.assertRaises(ValueError):
                validate_runtime("ffmpeg")


if __name__ == "__main__":
    unittest.main()
