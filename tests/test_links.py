import unittest

from spotdesk.links import normalize_spotify_link

ID = "0123456789ABCDEFGHIJKL"
BASE = "https://open.spotify.com"


class SpotifyLinkTests(unittest.TestCase):
    def test_resource_types(self):
        for kind in ("track", "album", "playlist", "artist"):
            with self.subTest(kind=kind):
                url = f"{BASE}/{kind}/{ID}"
                self.assertEqual(normalize_spotify_link(url), url)

    def test_share_parameters_and_whitespace(self):
        url = f"{BASE}/track/{ID}"
        self.assertEqual(normalize_spotify_link(f"  {url}/?si=test#fragment\n"), url)

    def test_localized_links(self):
        for locale in ("it", "pt-BR"):
            url = f"{BASE}/intl-{locale}/track/{ID}?si=test"
            self.assertEqual(normalize_spotify_link(url), f"{BASE}/track/{ID}")

    def test_invalid_urls(self):
        invalid = (
            "",
            f"http://open.spotify.com/track/{ID}",
            f"https://open.spotify.com.example.org/track/{ID}",
            f"https://user@open.spotify.com/track/{ID}",
            f"https://open.spotify.com:443/track/{ID}",
            f"{BASE}/episode/{ID}",
            f"{BASE}/track/short",
            f"{BASE}/track/{ID}/extra",
            f"{BASE}/track/{ID[:10]}\n{ID[10:]}",
            f"{BASE}/track/../{ID}",
            f"{BASE}/track/{ID[:-1]}%41",
        )
        for url in invalid:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    normalize_spotify_link(url)
