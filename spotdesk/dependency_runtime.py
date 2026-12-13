"""Process-local environment for the explicitly managed dependency mode."""
import os
from pathlib import Path
import re
import shlex

from spotdesk.dependency_install import _generation, _inputs, _ordinary
from spotdesk.dependency_manifest import HOSTS, VERSION, native_assets


ENV = "SPOTDESK_MANAGED_BIN"


def prepare_root(base):
    """Create only the two app-owned directory components beneath OS user data."""
    base = Path(base)
    if not base.is_absolute():
        raise ValueError("Invalid user data directory")
    base.mkdir(parents=True, exist_ok=True)
    root = base.resolve(strict=True)
    for name in ("SpotDesk", "dependencies"):
        root = root / name
        root.mkdir(mode=0o700, exist_ok=True)
        _ordinary(root, directory=True)
    return root


def managed_directory():
    value = os.environ.get(ENV)
    return Path(value) if value else None


def _binary(directory, name):
    return directory / (name + (".exe" if os.name == "nt" else ""))


def managed_ffmpeg():
    directory = managed_directory()
    return str(_binary(directory, "ffmpeg")) if directory is not None else None


def activate(directory):
    """Called after the setup worker verified the exact generation, no global PATH."""
    directory = Path(directory)
    if not directory.is_absolute():
        raise ValueError("Invalid managed dependency path")
    if os.name == "nt":
        windows = Path(os.environ["SystemRoot"])
        system = (windows / "System32", windows)
        os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
    else:
        system = tuple(Path(p) for p in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"))
    # Deno 2.9 creates a Node compatibility shim when no Node is on PATH.
    # On Windows it hard-links deno.exe, violating our single-link pin.
    # yt-dlp uses Deno directly; disable the unrelated shim for managed use.
    os.environ["DENO_DISABLE_NODE_SHIM"] = "1"
    os.environ["PATH"] = os.pathsep.join(map(str, (directory, *system)))
    os.environ[ENV] = str(directory)


def validate_runtime(ffmpeg):
    """Rehash exactly the chosen generation in the worker, never silently switch.

    No managed environment means the explicit development/diagnostic mode.
    A corrupted managed generation fails closed rather than using PATH or
    another version. This is not a defense against a hostile same-user process
    replacing files after validation.
    """
    directory = managed_directory()
    if directory is None:
        return None
    if (not directory.is_absolute()
            or not re.fullmatch(re.escape(VERSION) + r"-[a-f0-9]{32}", directory.name)):
        raise ValueError("Invalid managed dependency generation")
    assets = native_assets()
    root, identity = _inputs(directory.parent, VERSION, assets, HOSTS)
    directory = root / directory.name
    if str(_binary(directory, "ffmpeg")) != ffmpeg:
        raise ValueError("Unexpected FFmpeg path")
    _generation(root, identity, directory, assets, lambda: False)
    activate(directory)
    return str(_binary(directory, "ffmpeg"))


def downloader_options():
    directory = managed_directory()
    if directory is None:
        return {}
    # spotDL 4.6.0's local-cache options can override PATH; explicitly set
    # yt-dlp's JS runtime and FFmpeg location using upstream's supported options.
    return {"yt_dlp_args": shlex.join([
        "--js-runtimes", "deno:" + str(_binary(directory, "deno")),
        "--ffmpeg-location", str(directory),
        # Each worker is isolated; avoid persistent yt-dlp cache files in
        # the music workspace. This does not remove any existing cache.
        "--no-cache-dir",
    ])}
