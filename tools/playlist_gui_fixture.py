"""CI-only entry point: replace only upstream metadata and source matching.

Never include this module in an application bundle or production dispatch.
The real guarded playlist worker launches real fresh download children.
"""
from pathlib import Path
import os
import sys
from unittest.mock import patch
from urllib.parse import urlsplit

from spotdesk import download_probe, playlist_worker


def main():
    args = sys.argv[1:]
    child = args[0] == "--child"
    if child:
        args = args[1:]
    source = args[0]
    parsed = urlsplit(source)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.path != "/tone.wav":
        raise ValueError("CI fixture only accepts loopback audio")
    if child:
        original = download_probe.download_track

        def controlled(url, ffmpeg, emit, **options):
            if url == os.environ.get("SPOTDESK_FIXTURE_FAIL_URL"):
                raise ValueError("Controlled download failure")
            from spotdl.types.song import Song
            from spotdl.utils.config import get_temp_path
            from spotdl.utils.deno import is_deno_installed

            assert is_deno_installed(), "spotDL cannot locate Deno"

            assert get_temp_path().resolve().is_relative_to(Path.cwd().parent / "home")
            song = Song(
                name=url.rsplit("/", 1)[-1][0], artists=["Fixture"], artist="Fixture",
                genres=[], disc_number=1, disc_count=1, album_name="Diagnostic",
                album_artist="Fixture", duration=2, year=2026, date="2026-01-01",
                track_number=1, tracks_count=2, song_id=url.rsplit("/", 1)[-1],
                explicit=False, publisher="", url=url, isrc=None, cover_url=None,
                copyright_text=None, album_id="fixture", download_url=source,
            )
            with patch.object(download_probe, "initialize_spotify"), \
                    patch.object(Song, "from_url", return_value=song):
                return original(url, ffmpeg, emit, **options)

        sys.argv = [sys.argv[0], *args[1:]]
        with patch.object(download_probe, "download_track", side_effect=controlled):
            return download_probe.main()

    original_command = playlist_worker._download_command

    def fixture_command(track, destination, ffmpeg, **options):
        command = original_command(track, destination, ffmpeg, **options)
        if getattr(sys, "frozen", False):
            assert command[1] == "--download-worker"
            return [sys.executable, "--fixture-worker", "--child", source, *command[2:]]
        assert command[1:3] == ["-m", "spotdesk.download_probe"]
        return [sys.executable, "-m", "tools.playlist_gui_fixture", "--child", source, *command[3:]]

    with patch.object(playlist_worker, "_download_command", side_effect=fixture_command):
        return playlist_worker.main()


if __name__ == "__main__":
    raise SystemExit(main())
