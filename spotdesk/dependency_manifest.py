"""Versioned native dependency pins from the M13 native probes.

These are validated development candidates, not binary distribution clearance.
See docs/dependency-evidence.md before changing the pins.
"""
import platform
import sys

from spotdesk.dependency_install import Asset, Binary


VERSION = "ffmpeg9.1-deno2.9.9"
HOSTS = frozenset({"github.com", "release-assets.githubusercontent.com",
                   "objects.githubusercontent.com", "ffmpeg.martin-riedl.de"})
WIN = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"
PREFIX = "ffmpeg-9.1-essentials_build/bin/"
MAC = "https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1/"
DENO = "https://github.com/denoland/deno/releases/download/v2.9.9/deno-"

WINDOWS = (
    Asset(WIN, 119467219, "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
          (Binary(PREFIX + "ffmpeg.exe", "ffmpeg.exe", 110590976,
                  "ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07"),
           Binary(PREFIX + "ffprobe.exe", "ffprobe.exe", 110374912,
                  "df0199f606faa88e9ad192732a7c3987acfb647663534c297772e17730611a08"))),
    Asset(DENO + "x86_64-pc-windows-msvc.zip", 44360302,
          "efdeb5d780faba02b4af2dddaaae6b360c188f97f0e43774df56e0240b7aeade",
          (Binary("deno.exe", "deno.exe", 101419296,
                  "0c4af03c7512cd49fb3133539a75d4df13359ea4dc60fbf0029c8303ec061b88"),)),
)
MACOS = (
    Asset(MAC + "ffmpeg.zip", 28623086, "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1",
          (Binary("ffmpeg", "ffmpeg", 66848272,
                  "bc18dd239c4e699e080f0d92d3707004a160da54e12f8d4946e4145080143d40"),)),
    Asset(MAC + "ffprobe.zip", 28541295, "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd",
          (Binary("ffprobe", "ffprobe", 66656944,
                  "9f0f5582b5d59c26279309b71fa8d7e2cec23910a2dfb0212e6724f2e18a521d"),)),
    Asset(DENO + "aarch64-apple-darwin.zip", 39730351,
          "09a92f9c78ae8f6215631156dd5585f038aa81f9e20d185d6f8a7dcfe925e17f",
          (Binary("deno", "deno", 84147312,
                  "ae2721a7c8ab143131475fe3c28f36ac8b8a0fc0570821cb441e39e2f9e7f98d"),)),
)


def native_assets(system=None, machine=None):
    key = (sys.platform if system is None else system,
           (platform.machine() if machine is None else machine).lower())
    if key == ("win32", "amd64"):
        return WINDOWS
    if key == ("darwin", "arm64"):
        return MACOS
    raise ValueError("Unsupported native dependency platform")
