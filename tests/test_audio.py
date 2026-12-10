import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from spotdesk.audio import BITRATES, audio_options, audio_suffix, source_url
from spotdesk.duplicates import inspect_existing_audio, unchanged_existing_audio
from spotdesk.publication import (Destination, _file_snapshot, create_child_directory,
                                  publish_verified, stage_audio)


class AudioOptionsTests(unittest.TestCase):
    def test_defaults_and_supported_rates(self):
        for fmt, rates in BITRATES.items():
            with self.subTest(format=fmt):
                self.assertEqual(audio_options(fmt), (fmt, "auto" if rates else "disable"))
                self.assertEqual(audio_suffix(fmt), "." + fmt)
                for rate in rates:
                    self.assertEqual(audio_options(fmt, rate), (fmt, rate))

    def test_invalid_options_rejected(self):
        for fmt, rate in (("../mp3", None), ("MP3", None), ([], None), ("flac", "320k"),
                          ("wav", "auto"), ("m4a", "320k"), ("mp3", "disable"),
                          ("opus", "192"), ("ogg", "128k -y"), ("mp3", [])):
            with self.subTest(format=fmt, rate=rate), self.assertRaises(ValueError):
                audio_options(fmt, rate)

    def test_missing_ambiguous_and_empty_url(self):
        for tags in (None, {}, {"woas": []}, {"woas": [""]}, {"woas": ["one", "two"]}):
            with self.subTest(tags=tags), self.assertRaises(ValueError):
                source_url(SimpleNamespace(tags=tags), "flac")

    def test_other_format_not_verified_as_mp3(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "track.flac").write_bytes(b"fixture")
            track = {"url": "https://open.spotify.com/track/" + "A" * 22, "duration": 4}
            with patch("spotdesk.duplicates.read_audio") as read:
                self.assertIsNone(inspect_existing_audio(root, "track.flac", track, "ffmpeg",
                                                         audio_format="mp3"))
                read.assert_not_called()
            self.assertFalse(unchanged_existing_audio(root, "track.flac", [0] * 6,
                                                      audio_format="mp3"))

    def test_staging_publication_and_conflict_for_each_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Destination.capture(tmp)
            for fmt in BITRATES:
                with self.subTest(format=fmt):
                    job = create_child_directory(destination, "spotdesk-probe-" + fmt)
                    work = create_child_directory(job, "work")
                    audio = work.root / ("audio." + fmt)
                    audio.write_bytes(b"verified fixture")
                    snapshot = _file_snapshot(audio.lstat())
                    result = stage_audio(job, work, snapshot, audio_format=fmt)
                    self.assertEqual(result, job.root / ("result." + fmt))
                    self.assertFalse(audio.exists())
                    snapshot = _file_snapshot(result.lstat())
                    target = destination.root / ("song." + fmt)
                    target.write_bytes(b"user file")
                    with self.assertRaises(FileExistsError):
                        publish_verified(destination, target.name, job, result,
                                         snapshot=snapshot, audio_format=fmt)
                    self.assertEqual(target.read_bytes(), b"user file")
                    self.assertEqual(result.read_bytes(), b"verified fixture")
                    path, retained = publish_verified(destination, "new." + fmt, job, result,
                                                      snapshot=snapshot, audio_format=fmt)
                    self.assertFalse(retained)
                    self.assertEqual(path.read_bytes(), b"verified fixture")
