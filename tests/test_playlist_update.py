import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mutagen.id3 import ID3, WOAS

from spotdesk.playlist_update import PlaylistEntry, plan_playlist_update, render_m3u8


def track(letter, position, title=None):
    return {"url": "https://open.spotify.com/track/" + letter * 22,
            "title": title or letter, "artists": ["Fixture"],
            "duration": 2, "list_position": position}


class PlaylistUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.old = self.root / "Mix" / "01 - Fixture - A.mp3"
        self.old.parent.mkdir()
        self.old.write_bytes(b"old A")
        self.removed = self.old.parent / "02 - Fixture - Z.mp3"
        self.removed.write_bytes(b"removed Z")

    def plan(self, tracks, previous_paths=None, **options):
        return plan_playlist_update(self.root, tracks, "ffmpeg", playlist_name="Mix",
                                    previous_paths=previous_paths, **options)

    def test_reorder_add_remove_and_repeat(self):
        a, b = track("A", 2), track("B", 1)
        previous = {a["url"]: self.old.relative_to(self.root)}
        with patch("spotdesk.playlist_update.verified_existing_audio", return_value=self.old) as verify:
            entries = self.plan([b, a, track("A", 3)], previous)
        self.assertEqual([e.state for e in entries], ["missing", "existing", "existing"])
        self.assertEqual(entries[0].relative.as_posix(), "Mix/01 - Fixture - B.mp3")
        self.assertEqual(entries[1].relative, entries[2].relative)
        self.assertEqual(verify.call_count, 2)
        self.assertEqual(self.old.read_bytes(), b"old A")
        self.assertEqual(self.removed.read_bytes(), b"removed Z")
        self.assertFalse((self.root / entries[0].relative).exists())
        with self.assertRaises(ValueError):
            render_m3u8(entries)

    def test_existing_unverified_is_conflict(self):
        a = track("A", 1)
        with patch("spotdesk.playlist_update.verified_existing_audio", return_value=None):
            entry = self.plan([a])[0]
        self.assertEqual((entry.state, entry.conflict), ("conflict", "existing_path"))
        self.assertEqual(self.old.read_bytes(), b"old A")

    def test_existing_verified_at_current_path(self):
        with patch("spotdesk.playlist_update.verified_existing_audio", return_value=self.old):
            entry = self.plan([track("A", 1)])[0]
        self.assertEqual(entry.state, "existing")
        self.assertEqual(entry.relative, self.old.relative_to(self.root))

    def test_missing_previous_and_collision(self):
        a, b = track("A", 1, "Same"), track("B", 2, "Same")
        with patch("spotdesk.playlist_update.verified_existing_audio", return_value=None):
            entries = self.plan([a, b], {a["url"]: Path("missing.mp3")}, numbering="none")
        self.assertEqual([e.state for e in entries], ["missing", "conflict"])
        self.assertEqual(entries[1].conflict, "planned_collision")

    def test_m3u8_order_unicode_and_repeats(self):
        a = PlaylistEntry(track("A", 1)["url"], Path("Mix", "Café.mp3"), "existing")
        b = PlaylistEntry(track("B", 2)["url"], Path("#song.mp3"), "existing")
        self.assertEqual(render_m3u8([b, a, b]).decode("utf-8"),
                         "#EXTM3U\n./#song.mp3\n./Mix/Café.mp3\n./#song.mp3\n")
        for path in (Path("../bad.mp3"), Path("bad\nname.mp3"), self.root / "abs.mp3"):
            with self.assertRaises(ValueError):
                render_m3u8([PlaylistEntry(a.url, path, "existing")])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg unavailable")
    def test_real_audio_reorder_and_add(self):
        a, b = track("A", 2), track("B", 1)
        self.old.unlink()
        ffmpeg = shutil.which("ffmpeg")
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=2", "-c:a", "libmp3lame",
                        str(self.old)], check=True)
        tags = ID3(self.old)
        tags.add(WOAS(url=a["url"]))
        tags.save(self.old)
        original = self.old.read_bytes()
        entries = plan_playlist_update(
            self.root, [b, a], ffmpeg, playlist_name="Mix",
            previous_paths={a["url"]: self.old.relative_to(self.root)},
        )
        self.assertEqual([e.state for e in entries], ["missing", "existing"])
        self.assertEqual(entries[1].relative, self.old.relative_to(self.root))
        self.assertEqual(self.old.read_bytes(), original)
        self.assertEqual(self.removed.read_bytes(), b"removed Z")
        self.assertFalse((self.root / entries[0].relative).exists())

    def test_previous_corrupt_file_does_not_fall_back_to_new_path(self):
        a = track("A", 9)
        with patch("spotdesk.playlist_update.verified_existing_audio", return_value=None):
            entry = self.plan([a], {a["url"]: self.old.relative_to(self.root)})[0]
        self.assertEqual((entry.state, entry.conflict), ("conflict", "previous_unverified"))
        self.assertEqual(entry.relative, self.old.relative_to(self.root))
        self.assertEqual(self.old.read_bytes(), b"old A")

    def test_scoped_preview_never_adopts_unknown_file(self):
        a = track("A", 1)
        with patch("spotdesk.playlist_update.verified_existing_audio") as verify:
            entries = self.plan([a], scope_prefix="Scope")
            self.assertEqual(entries[0].state, "missing")
            self.assertFalse((self.root / "Scope").exists())
            target = self.root / entries[0].relative
            target.parent.mkdir(parents=True)
            target.write_bytes(b"unknown")
            entries = self.plan([a], scope_prefix="Scope")
            self.assertEqual(entries[0].state, "conflict")
            verify.assert_not_called()
        self.assertEqual(target.read_bytes(), b"unknown")

    def test_scoped_repeat_missing_is_one_path(self):
        entries = self.plan([track("A", 1), track("B", 2), track("A", 3)],
                            scope_prefix="Scope")
        self.assertEqual([entry.state for entry in entries], ["missing"] * 3)
        self.assertEqual(entries[0], entries[2])
        self.assertNotEqual(entries[0].relative, entries[1].relative)
        self.assertFalse((self.root / "Scope").exists())

    def test_scoped_previous_path_must_stay_inside_scope(self):
        a = track("A", 1)
        with self.assertRaises(ValueError):
            self.plan([a], {a["url"]: self.old.relative_to(self.root)}, scope_prefix="Scope")

    def test_export_rejects_mixed_format_and_unsafe_paths(self):
        a = PlaylistEntry(track("A", 1)["url"], Path("A.flac"), "existing")
        self.assertEqual(render_m3u8([a, a], audio_format="flac"),
                         b"#EXTM3U\n./A.flac\n./A.flac\n")
        with self.assertRaises(ValueError):
            render_m3u8([a])
        for raw in ("../A.flac", "A.mp3", "C:/A.flac"):
            with self.assertRaises(ValueError):
                render_m3u8([PlaylistEntry(a.url, Path(raw), "existing")], audio_format="flac")
