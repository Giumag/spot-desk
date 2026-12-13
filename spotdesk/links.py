"""Validate and normalize public Spotify resource URLs."""
import re
from urllib.parse import urlsplit

_RESOURCE = re.compile(r"/(?:intl-[A-Za-z]{2}(?:-[A-Za-z]{2})?/)?(track|album|playlist|artist)/([A-Za-z0-9]{22})/?", re.ASCII)


def normalize_spotify_link(value: str) -> str:
    """Return a canonical public resource URL, without sharing parameters."""
    value = value.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("Invalid Spotify URL")
    try:
        parts = urlsplit(value)
    except ValueError as exc:
        raise ValueError("Invalid Spotify URL") from exc
    if parts.scheme != "https" or parts.netloc.lower() != "open.spotify.com":
        raise ValueError("Expected an https://open.spotify.com link")
    match = _RESOURCE.fullmatch(parts.path)
    if not match:
        raise ValueError("Expected a track, album, playlist or artist link")
    kind, resource_id = match.groups()
    return f"https://open.spotify.com/{kind}/{resource_id}"


def normalize_spotify_links(text: str) -> list[str]:
    """Normalize one link per line, preserving order and removing duplicates.

    Reject the entire import on an invalid line; never silently drop a request.
    """
    links = []
    seen = set()
    for number, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            url = normalize_spotify_link(line)
        except ValueError as exc:
            raise ValueError(f"Invalid Spotify link on line {number}.") from exc
        if url not in seen:
            seen.add(url)
            links.append(url)
    if not links:
        raise ValueError("Paste at least one public Spotify link.")
    return links


def cover_url(value):
    """Only direct HTTPS Spotify image CDN objects; no credentials or redirects."""
    if isinstance(value, str) and re.fullmatch(r"https://i\.scdn\.co/image/[a-fA-F0-9]{40,64}", value, re.ASCII):
        return value
    return None
