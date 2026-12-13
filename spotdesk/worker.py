"""One-shot metadata worker. Standard output contains JSON events only."""
import argparse
import contextlib
import json
import sys

from spotdesk.links import cover_url, normalize_spotify_link


def initialize_spotify():
    from spotdl.utils.config import SPOTIFY_OPTIONS
    from spotdl.utils.spotify import SpotifyClient

    settings = dict(SPOTIFY_OPTIONS)
    settings.update(
        user_auth=False, headless=True, no_cache=True,
        use_cache_file=False, use_official_api=False, auth_token=None,
    )
    SpotifyClient.init(**settings)


def resolve_preview(url):
    # Use the pinned upstream metadata-only path, without constructing Downloader.
    from spotdesk.process_guard import configure_worker_subprocesses
    configure_worker_subprocesses()
    from spotdl.utils.search import get_simple_songs

    initialize_spotify()
    return [song.json for song in get_simple_songs([url])]


def run_preview(value, output):
    def emit(event, **fields):
        print(json.dumps({"event": event, **fields}), file=output, flush=True)

    try:
        url = normalize_spotify_link(value)
    except ValueError:
        emit("error", code="invalid_link", message="Invalid public Spotify URL.")
        return 2

    emit("started", operation="preview", url=url)
    try:
        # Keep upstream console output out of the structured event stream.
        with contextlib.redirect_stdout(sys.stderr):
            songs = resolve_preview(url)
        tracks = []
        unavailable = 0
        for song in songs:
            try:
                track_url = normalize_spotify_link(song.get("url") or "")
                if "/track/" not in track_url or not song.get("name"):
                    raise ValueError
            except ValueError:
                unavailable += 1
                continue
            tracks.append({
                "url": track_url,
                "title": song["name"],
                "artists": song.get("artists"),
                "album": song.get("album_name"),
                "cover_url": cover_url(song.get("cover_url")),
                "album_artist": song.get("album_artist"),
                "disc_count": song.get("disc_count"),
                "album_id": song.get("album_id"),
                "duration": song.get("duration"),
                "track_number": song.get("track_number"),
                "disc_number": song.get("disc_number"),
                "list_name": song.get("list_name"),
                "list_position": song.get("list_position"),
                "list_length": song.get("list_length"),
            })
        if not tracks:
            emit("error", code="no_tracks", message="No usable tracks returned.")
            return 1
        emit("preview", tracks=tracks, unavailable_returned=unavailable)
        return 0
    except Exception as exc:
        # Do not expose raw exception messages or credentials in protocol events.
        emit("error", code="metadata_failed", error_type=type(exc).__name__,
             message="Could not retrieve Spotify metadata.")
        return 1


def main():
    parser = argparse.ArgumentParser(description="SpotDesk metadata worker")
    parser.add_argument("operation", choices=["preview"])
    parser.add_argument("url")
    args = parser.parse_args()
    return run_preview(args.url, sys.stdout)


if __name__ == "__main__":
    raise SystemExit(main())
