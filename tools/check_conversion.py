"""Offline audio conversion integration test using a generated tone."""
import asyncio
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import wave

from spotdl.utils.ffmpeg import async_convert


FORMATS = {
    "mp3": ("mp3", "128k"),
    "m4a": ("aac", "128k"),
    "flac": ("flac", None),
    "wav": ("pcm_s16le", None),
    "ogg": ("vorbis", "128k"),
    "opus": ("opus", "128k"),
}


def create_tone(path):
    rate = 44100
    samples = [int(4000 * math.sin(2 * math.pi * 440 * i / rate))
               for i in range(rate * 2)]
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(struct.pack(f"<{len(samples)}h", *samples))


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
        failed = []
        for extension, (codec, bitrate) in FORMATS.items():
            output = root / f"converted.{extension}"
            progress = []
            try:
                success, error = await asyncio.wait_for(
                    async_convert(
                        source, output, ffmpeg=ffmpeg, output_format=extension,
                        bitrate=bitrate, progress_handler=progress.append,
                    ), timeout=60,
                )
                if not success or not output.is_file() or output.stat().st_size == 0:
                    raise RuntimeError(f"Conversion failed: {error}")
                probe = subprocess.run(
                    [ffprobe, "-v", "error", "-select_streams", "a:0",
                     "-show_entries", "stream=codec_name:format=duration",
                     "-of", "json", str(output)],
                    capture_output=True, text=True, check=True, timeout=15,
                )
                info = json.loads(probe.stdout)
                if info["streams"][0]["codec_name"] != codec:
                    raise RuntimeError("Unexpected codec")
                duration = float(info["format"]["duration"])
                if not 1.8 <= duration <= 2.2:
                    raise RuntimeError(f"Unexpected duration: {duration}")
                if not progress or progress[0] != 0 or progress[-1] != 100:
                    raise RuntimeError(f"Unexpected progress callbacks: {progress}")
                # Decode the entire output as well; metadata alone is not enough.
                subprocess.run(
                    [ffmpeg, "-v", "error", "-xerror", "-i", str(output),
                     "-map", "0:a:0", "-f", "null", "-"],
                    check=True, timeout=15,
                )
                print(f"PASS {extension}: {codec}, {duration:.3f}s, callbacks={len(progress)}")
            except Exception as exc:
                failed.append(extension)
                print(f"FAIL {extension}: {exc}")
        if failed:
            raise RuntimeError("Failed formats: " + ", ".join(failed))


if __name__ == "__main__":
    asyncio.run(check())
