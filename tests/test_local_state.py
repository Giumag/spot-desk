import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings

from spotdesk.local_state import DEFAULT_LAYOUT, LocalState, STATES, validated_layout


class LocalStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "settings.ini")
        self.state = self.open()

    def open(self):
        return LocalState(QSettings(self.path, QSettings.Format.IniFormat))

    def test_defaults_roundtrip_and_clear(self):
        value = dict(destination=self.temp.name, layout=dict(DEFAULT_LAYOUT, audio_format="flac", bitrate="disable"))
        self.state.save_defaults(value)
        self.assertEqual(self.open().defaults(), value)
        self.state.clear_defaults()
        self.assertIsNone(self.open().defaults())

    def test_invalid_layout_and_default_refused(self):
        for value in (dict(DEFAULT_LAYOUT, bitrate="disable"), dict(DEFAULT_LAYOUT, all_artists=1),
                      dict(DEFAULT_LAYOUT, preset="unknown"), dict(DEFAULT_LAYOUT, authorized=True)):
            with self.assertRaises(ValueError):
                validated_layout(value)
        with self.assertRaises(ValueError):
            self.state.save_defaults(dict(destination="relative", layout=DEFAULT_LAYOUT))
        self.state.settings.setValue("defaults", "{broken")
        self.state.settings.sync()
        self.assertIsNone(self.open().defaults())

    def test_presets_require_explicit_replace(self):
        self.state.save_preset("Test", DEFAULT_LAYOUT)
        with self.assertRaises(ValueError):
            self.state.save_preset("Test", DEFAULT_LAYOUT)
        with self.assertRaises(ValueError):
            self.state.save_preset("  ", DEFAULT_LAYOUT)
        alternate = dict(DEFAULT_LAYOUT, preset="playlist-artist")
        self.state.save_preset("Test", alternate, replace=True)
        self.assertEqual(self.open().presets(), {"Test": alternate})
        self.state.remove_preset("Test")
        self.assertEqual(self.open().presets(), {})

    def test_history_bounded_and_clear_is_separate(self):
        self.state.save_preset("Test", DEFAULT_LAYOUT)
        summary = dict(title="Fixture", outcome="completed",
                       counts={key: int(key == "Completed") for key in STATES})
        with patch("spotdesk.local_state.HISTORY_LIMIT", 2):
            for seconds in range(3):
                self.state.record(summary, seconds)
            self.assertEqual([x["seconds"] for x in self.open().history()], [2, 1])
        self.assertEqual(len(self.open().history()), 2)
        with self.assertRaises(ValueError):
            self.state.record(dict(summary, path="/not/saved"), 0)
        self.state.clear_history()
        self.assertEqual(self.open().history(), [])
        self.assertIn("Test", self.open().presets())


if __name__ == "__main__":
    unittest.main()
