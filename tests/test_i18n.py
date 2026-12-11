import string
import unittest
from unittest.mock import patch

from PySide6.QtCore import QLocale

from spotdesk.i18n import IT, resolve_language, translator


class TranslationTests(unittest.TestCase):
    def test_catalogue_placeholders_match(self):
        formatter = string.Formatter()
        for source, translated in IT.items():
            with self.subTest(source=source):
                fields = lambda text: sorted(name for _, name, _, _ in formatter.parse(text) if name is not None)
                self.assertEqual(fields(source), fields(translated))

    def test_system_and_explicit_languages(self):
        with patch("spotdesk.i18n.QLocale.system", return_value=QLocale("it_IT")):
            self.assertEqual(resolve_language("system"), "it")
            self.assertEqual(resolve_language("en"), "en")
        with patch("spotdesk.i18n.QLocale.system", return_value=QLocale("fr_FR")):
            self.assertEqual(resolve_language(), "en")
            self.assertEqual(resolve_language("it"), "it")

    def test_translation_keeps_data_literal(self):
        translate = translator("it")
        self.assertEqual(translate("Completed: {path}", path="{name}/Album"), "Completato: {name}/Album")
        self.assertEqual(translator("en")("Preview"), "Preview")
        self.assertEqual(translate("unknown"), "unknown")


if __name__ == "__main__":
    unittest.main()
