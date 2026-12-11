import unittest

from spotdesk.links import normalize_spotify_link, normalize_spotify_links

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

    def test_multiline_order_and_canonical_duplicates(self):
        track = f"{BASE}/track/{ID}"
        playlist = f"{BASE}/playlist/{ID}"
        album = f"{BASE}/album/{ID}"
        text = f"  {track}?si=share\r\n\n{playlist}\n{BASE}/intl-it/track/{ID}\n{album}"
        self.assertEqual(normalize_spotify_links(text), [track, playlist, album])

    def test_multiline_rejects_entire_invalid_import(self):
        track = f"{BASE}/track/{ID}"
        with self.assertRaisesRegex(ValueError, "line 3"):
            normalize_spotify_links(f"{track}\n\nnot a link\n{track}")
        with self.assertRaisesRegex(ValueError, "at least one"):
            normalize_spotify_links("  \r\n\n")
