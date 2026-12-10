"""Supported spotDL audio options and format-specific metadata inspection.

No source-quality claims: requested lossy bitrates are encoder parameters.
Only repair upstream omissions in a newly produced, isolated writable file.
"""
from mutagen import File
from mutagen.flac import FLAC
from mutagen.id3 import TPE2, TPOS, WOAS
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE


BITRATES = {
    "mp3": ("96k", "128k", "192k", "256k", "320k"),
    "m4a": ("96k", "128k", "192k", "256k"),
    "flac": (),
    "wav": (),
    "ogg": ("96k", "128k", "192k"),
    "opus": ("96k", "128k", "192k"),
}

DEMUXERS = {
    "mp3": "mp3", "m4a": "mov", "flac": "flac",
    "wav": "wav", "ogg": "ogg", "opus": "ogg",
}

_TYPES = {
    "mp3": MP3, "m4a": MP4, "flac": FLAC,
    "wav": WAVE, "ogg": OggVorbis, "opus": OggOpus,
}


def audio_options(audio_format="mp3", bitrate=None):
    """Validate untrusted input; return exact spotDL format and bitrate tokens."""
    if not isinstance(audio_format, str) or audio_format not in BITRATES:
        raise ValueError("Unsupported audio format")
    rates = BITRATES[audio_format]
    if bitrate is None:
        bitrate = "auto" if rates else "disable"
    if not isinstance(bitrate, str) or bitrate not in (("auto", *rates) if rates else ("disable",)):
        raise ValueError("Unsupported bitrate for audio format")
    return audio_format, bitrate


def audio_suffix(audio_format):
    return "." + audio_options(audio_format)[0]


def read_audio(stream, audio_format):
    """Inspect actual container/codec, not merely the requested extension."""
    audio_options(audio_format)
    stream.seek(0)
    audio = File(stream)
    if type(audio) is not _TYPES[audio_format]:
        raise ValueError("Unexpected audio container")
    if audio_format == "m4a" and not audio.info.codec.startswith("mp4a.40."):
        raise ValueError("Expected AAC audio")
    if audio_format == "wav" and audio.info.audio_format != 1:
        raise ValueError("Expected PCM WAV")
    if not audio.info.length > 0:
        raise ValueError("Invalid audio duration")
    return audio


def source_url(audio, audio_format):
    """Require one nonempty identity tag. Never infer identity from filenames."""
    audio_options(audio_format)
    if audio.tags is None:
        raise ValueError("Missing audio tags")
    if audio_format in ("mp3", "wav"):
        values = [frame.url for frame in audio.tags.getall("WOAS")]
    elif audio_format == "m4a":
        values = [value.decode("utf-8") for value in audio.tags.get("----:spotdl:WOAS", [])]
    else:
        values = audio.tags.get("woas", [])
    if len(values) != 1 or not isinstance(values[0], str) or not values[0].strip():
        raise ValueError("Missing or ambiguous source URL")
    return values[0]


def repair_upstream_tags(stream, audio_format, song):
    """Fill verified spotDL 4.6.0 omissions using only supplied Song metadata.

    The caller must exclusively own the writable staged file. Never call this
    on a file found during duplicate verification or on an existing user file.
    """
    audio_options(audio_format)
    if audio_format not in ("m4a", "wav"):
        return
    audio = read_audio(stream, audio_format)
    if audio.tags is None:
        raise ValueError("Missing upstream metadata")
    if audio_format == "m4a":
        if not song.isrc:
            return
        audio.tags["----:spotdl:ISRC"] = [song.isrc.encode("utf-8")]
    else:
        audio.tags.add(WOAS(url=song.url))
        if song.album_artist:
            audio.tags.add(TPE2(encoding=3, text=song.album_artist))
        if song.disc_number:
            number = str(song.disc_number)
            if song.disc_count:
                number += "/" + str(song.disc_count)
            audio.tags.add(TPOS(encoding=3, text=number))
    audio.save(stream)
