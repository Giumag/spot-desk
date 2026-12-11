"""Guarded one-shot local verification. No download or filesystem mutation."""
import argparse
import json
from pathlib import Path
import sys

from spotdesk.audio import audio_options
from spotdesk.dependency_runtime import validate_runtime
from spotdesk.duplicates import inspect_existing_audio
from spotdesk.publication import Destination


def run_verification(payload, ffmpeg, output):
    def emit(event, **fields):
        print(json.dumps({"event": event, **fields}), file=output, flush=True)

    try:
        root = Path(payload["root"])
        identity = payload["identity"]
        if (not root.is_absolute() or not isinstance(identity, (list, tuple))
                or len(identity) != 2 or any(type(value) is not int for value in identity)):
            raise ValueError("Invalid destination")
        destination = Destination(root, tuple(identity))
        destination.check()
        audio_format, _ = audio_options(payload.get("audio_format", "mp3"))
        try:
            ffmpeg = validate_runtime(ffmpeg) or ffmpeg
        except (OSError, ValueError, RuntimeError):
            emit("error", code="dependencies_invalid")
            return 1
        result = inspect_existing_audio(root, payload["relative"], payload["track"], ffmpeg,
                                        audio_format=audio_format)
        destination.check()
        if result is None:
            emit("error", code="existing_unverified")
            return 1
        path, snapshot = result
        emit("verified", path=str(path.relative_to(root)), snapshot=snapshot)
        return 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        emit("error", code="verification_failed")
        return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload")
    parser.add_argument("--ffmpeg", required=True)
    args = parser.parse_args()
    from spotdesk.process_guard import protect_worker

    protect_worker()
    try:
        payload = json.loads(args.payload)
    except ValueError:
        print(json.dumps({"event": "error", "code": "verification_failed"}), flush=True)
        return 1
    return run_verification(payload, args.ffmpeg, sys.stdout)


if __name__ == "__main__":
    raise SystemExit(main())
