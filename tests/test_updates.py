import json
import unittest

from spotdesk.updates import MAX_NOTES, MAX_RESPONSE, RELEASES, parse_release


def payload(**changes):
    return json.dumps(dict(dict(tag_name="v0.1.0", draft=False, prerelease=False,
                                body="Release notes"), **changes)).encode()


class ReleaseTests(unittest.TestCase):
    def test_stable_replaces_development(self):
        release = parse_release(payload(), "0.1.0-dev")
        self.assertEqual(release.tag, "v0.1.0")
        self.assertEqual(release.notes, "Release notes")
        self.assertEqual(release.url, RELEASES + "v0.1.0")

    def test_numeric_comparison_and_no_downgrades(self):
        self.assertIsNone(parse_release(payload(), "0.1.0"))
        self.assertIsNone(parse_release(payload(), "0.2.0"))
        self.assertIsNotNone(parse_release(payload(tag_name="v0.10.0"), "0.9.9"))

    def test_remote_url_and_assets_are_never_used(self):
        release = parse_release(payload(html_url="https://example.com", assets=[{"url": "https://example.com"}]))
        self.assertEqual(release.url, RELEASES + "v0.1.0")

    def test_invalid_or_nonstable_release(self):
        for changes in (dict(draft=True), dict(prerelease=True), dict(tag_name="../bad"),
                        dict(tag_name="v0.1.0-rc1"), dict(tag_name="01.1.0"),
                        dict(tag_name=None), dict(body=[])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                parse_release(payload(**changes))

    def test_bounds_and_invalid_json(self):
        with self.assertRaises(ValueError):
            parse_release(b" " * (MAX_RESPONSE + 1))
        with self.assertRaises(ValueError):
            parse_release(b"{")
        with self.assertRaises(ValueError):
            parse_release(b"[]")
        self.assertEqual(len(parse_release(payload(body="a" * (MAX_NOTES + 1))).notes), MAX_NOTES)

    def test_notes_are_optional(self):
        self.assertEqual(parse_release(payload(body=None)).notes, "")


if __name__ == "__main__":
    unittest.main()
