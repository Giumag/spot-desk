"""Offline native codec, bitrate and metadata capability probe (spotDL 4.6.0)."""
import asyncio
import base64
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import wave

from spotdesk.audio import repair_upstream_tags
from spotdesk.duplicates import inspect_existing_audio, unchanged_existing_audio

from mutagen import File
from mutagen.flac import Picture
from spotdl.types.song import Song
from spotdl.utils.ffmpeg import async_convert
from spotdl.utils.metadata import embed_metadata


# Candidate fixed rates, not promises of source quality or exact VBR bitrate.
FORMATS = {
    "mp3": ("mp3", ("96k", "128k", "192k", "256k", "320k")),
    "m4a": ("aac", ("96k", "128k", "192k", "256k")),
    "flac": ("flac", (None,)),
    "wav": ("pcm_s16le", (None,)),
    "ogg": ("vorbis", ("96k", "128k", "192k")),
    "opus": ("opus", ("96k", "128k", "192k")),
}
URL = "https://open.spotify.com/track/" + "A" * 22
ARTISTS = ["Fixture A", "Fixture B"]
ISRC = "USAAA2600001"
TITLE = "SpotDesk synthetic track"
LYRICS = "Synthetic lyrics for the metadata test."


def create_tone(path):
    rate = 44100
    with wave.open(str(path), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(rate)
        samples = []
        for i in range(rate * 4):
            samples.extend((int(6000 * math.sin(2 * math.pi * 440 * i / rate)),
                            int(5000 * math.sin(2 * math.pi * 660 * i / rate))))
        file.writeframes(struct.pack(f"<{len(samples)}h", *samples))


def fixture_song():
    return Song(name=TITLE, artists=ARTISTS, artist=ARTISTS[0], genres=["rock"],
                disc_number=2, disc_count=3, album_name="Fixture album",
                album_artist="Fixture compilation", duration=4, year=2026,
                date="2026-02-03", track_number=4, tracks_count=12,
                song_id=URL.rsplit("/", 1)[-1], explicit=False,
                publisher="Fixture publisher", url=URL, isrc=ISRC,
                cover_url="https://example.invalid/fixture.jpg", copyright_text=None,
                lyrics=LYRICS)


def read_tags(path, extension, cover):
    """Read the actual format tags, independent of upstream metadata extraction."""
    audio = File(path)
    if audio is None or audio.tags is None:
        raise ValueError("No readable metadata")
    tags = audio.tags

    def first(key):
        value = tags.get(key)
        return value[0] if value else None

    if extension in ("mp3", "wav"):
        def text(key):
            frame = tags.get(key)
            return "/".join(str(value) for value in frame.text) if frame else None

        url = tags.get("WOAS")
        return {
            "title": text("TIT2") == TITLE,
            "artists": text("TPE1") == "/".join(ARTISTS),
            "album": text("TALB") == "Fixture album",
            "album_artist": text("TPE2") == "Fixture compilation",
            "year": (text("TDRC") or "").startswith("2026"),
            "genre": (text("TCON") or "").lower() == "rock",
            "track": text("TRCK") == "4/12",
            "disc": text("TPOS") == "2/3",
            "url": url is not None and url.url == URL,
            "isrc": text("TSRC") == ISRC,
            "cover": any(frame.data == cover for frame in tags.getall("APIC")),
            "lyrics": any(frame.text == LYRICS for frame in tags.getall("USLT")),
        }
    if extension == "m4a":
        url = first("----:spotdl:WOAS")
        isrc = first("----:spotdl:ISRC")
        return {
            "title": first("\xa9nam") == TITLE,
            "artists": list(tags.get("\xa9ART", [])) == ARTISTS,
            "album": first("\xa9alb") == "Fixture album",
            "album_artist": first("aART") == "Fixture compilation",
            "year": (first("\xa9day") or "").startswith("2026"),
            "genre": (first("\xa9gen") or "").lower() == "rock",
            "track": first("trkn") == (4, 12),
            "disc": first("disk") == (2, 3),
            "url": url == URL.encode("utf-8"),
            "isrc": isrc == ISRC.encode("utf-8"),
            "cover": first("covr") == cover,
            "lyrics": first("\xa9lyr") == LYRICS,
        }
    pictures = (audio.pictures if extension == "flac" else
                [Picture(base64.b64decode(value)) for value in tags.get("metadata_block_picture", [])])
    return {
        "title": first("title") == TITLE,
        "artists": list(tags.get("artist", [])) == ARTISTS,
        "album": first("album") == "Fixture album",
        "album_artist": first("albumartist") == "Fixture compilation",
        "year": (first("date") or "").startswith("2026"),
        "genre": (first("genre") or "").lower() == "rock",
        "track": first("tracknumber") == "4" and first("tracktotal") == "12",
        "disc": first("discnumber") == "2" and first("disctotal") == "3",
        "url": first("woas") == URL,
        "isrc": first("isrc") == ISRC,
        "cover": any(picture.data == cover for picture in pictures),
        "lyrics": first("lyrics") == LYRICS,
    }


def check_metadata(output, extension, cover):
    # Only the synthetic cover HTTP response is substituted. No live services.
    with patch("spotdl.utils.metadata.requests.get", return_value=SimpleNamespace(content=cover)):
        embed_metadata(output, fixture_song())
    fields = read_tags(output, extension, cover)
    missing = {key for key, present in fields.items() if not present}
    print("METADATA " + json.dumps({"format": extension, "fields": fields,
                                    "missing": sorted(missing)}, sort_keys=True), flush=True)
    # Pinned upstream omissions: M4A ISRC and WAV album artist/disc/URL.
    # Do not silently pass other missing fields, or claim these are supported.
    known = {"m4a": {"isrc"}, "wav": {"album_artist", "disc", "url"}}.get(extension, set())
    if missing - known:
        raise RuntimeError(f"Unexpected metadata omissions: {sorted(missing - known)}")
    if extension in ("m4a", "wav"):
        with output.open("r+b") as stream:
            repair_upstream_tags(stream, extension, fixture_song())
    corrected = read_tags(output, extension, cover)
    if not all(corrected.values()):
        raise RuntimeError(f"Metadata after repair: {corrected}")
    print(f"PASS metadata repaired/complete {extension}", flush=True)

    # Read-only verification uses a protected descriptor, not a path passed to
    # FFmpeg. Recheck the snapshot and reject wrong identity/duration/extension.
    track = {"url": URL, "duration": 4}
    original = output.read_bytes()
    ffmpeg = shutil.which("ffmpeg")
    verified = inspect_existing_audio(output.parent, output.name, track, ffmpeg,
                                      audio_format=extension)
    if verified is None or not unchanged_existing_audio(
            output.parent, output.name, verified[1], audio_format=extension):
        raise RuntimeError("New audio could not be verified")
    for wrong in (dict(track, url=URL[:-1] + "B"), dict(track, duration=12)):
        if inspect_existing_audio(output.parent, output.name, wrong, ffmpeg,
                                  audio_format=extension) is not None:
            raise RuntimeError("Incorrect audio identity accepted")
    wrong_format = "mp3" if extension != "mp3" else "flac"
    if inspect_existing_audio(output.parent, output.name, track, ffmpeg,
                              audio_format=wrong_format) is not None:
        raise RuntimeError("Incorrect extension accepted")
    impostor = output.with_name("impostor." + wrong_format)
    impostor.write_bytes(original)
    if inspect_existing_audio(output.parent, impostor.name, track, ffmpeg,
                              audio_format=wrong_format) is not None:
        raise RuntimeError("Incorrect codec accepted")
    damaged = output.with_name("damaged." + extension)
    damaged.write_bytes(original[:len(original) // 2])
    if inspect_existing_audio(output.parent, damaged.name, track, ffmpeg,
                              audio_format=extension) is not None:
        raise RuntimeError("Truncated audio accepted")
    if output.read_bytes() != original:
        raise RuntimeError("Verification modified the audio")
    print(f"PASS read-only format and duplicate verification {extension}", flush=True)


async def check():
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("FFmpeg and FFprobe are required for this check")
    subprocess.run([ffmpeg, "-version"], check=True, timeout=15)
    with tempfile.TemporaryDirectory(prefix="spotdesk-conversion-") as directory:
        root = Path(directory)
        source = root / "tone.wav"
        create_tone(source)
        cover_path = root / "cover.jpg"
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=32x32",
                        "-frames:v", "1", "-threads", "1", str(cover_path)], check=True, timeout=15)
        cover = cover_path.read_bytes()
        failed = []
        for extension, (codec, bitrates) in FORMATS.items():
            for bitrate in bitrates:
                label = f"{extension}/{bitrate or 'no-fixed-rate'}"
                output = root / f"converted-{bitrate or 'default'}.{extension}"
                progress = []
                try:
                    success, error = await asyncio.wait_for(
                        async_convert(source, output, ffmpeg=ffmpeg, output_format=extension,
                                      bitrate=bitrate, progress_handler=progress.append), timeout=60)
                    if not success or not output.is_file() or output.stat().st_size == 0:
                        raise RuntimeError(f"Conversion failed: {error}")
                    probe = subprocess.run(
                        [ffprobe, "-v", "error", "-select_streams", "a:0",
                         "-show_entries", "stream=codec_name,channels,bit_rate:format=duration",
                         "-of", "json", str(output)], capture_output=True, text=True,
                        check=True, timeout=15)
                    info = json.loads(probe.stdout)
                    stream = info["streams"][0]
                    if stream["codec_name"] != codec or stream["channels"] != 2:
                        raise RuntimeError("Unexpected codec or channel count")
                    duration = float(info["format"]["duration"])
                    if not 3.8 <= duration <= 4.2:
                        raise RuntimeError(f"Unexpected duration: {duration}")
                    if not progress or progress[0] != 0 or progress[-1] != 100:
                        raise RuntimeError(f"Unexpected progress callbacks: {progress}")
                    # Measure before adding tags (cover bytes are not audio bitrate).
                    print(f"PASS {label}: {codec}, {duration:.3f}s, "
                          f"reported_bps={stream.get('bit_rate', 'unknown')}, "
                          f"container_bps={int(output.stat().st_size * 8 / duration)}", flush=True)
                    if bitrate in ("128k", None):
                        check_metadata(output, extension, cover)
                    subprocess.run([ffmpeg, "-v", "error", "-xerror", "-i", str(output),
                                    "-map", "0:a:0", "-f", "null", "-"],
                                   check=True, timeout=15)
                except Exception as exc:
                    failed.append(label)
                    print(f"FAIL {label}: {type(exc).__name__}: {exc}", flush=True)
        if failed:
            raise RuntimeError("Failed capabilities: " + ", ".join(failed))


if __name__ == "__main__":
    asyncio.run(check())
