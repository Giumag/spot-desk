"""Opt-in network smoke test. Retrieves public metadata only, never audio."""
import json
import subprocess
import sys

# Public track URL from the upstream Spotdl API example.
URL = "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"


def main():
    result = subprocess.run(
        [sys.executable, "-m", "spotdesk.worker", "preview", URL],
        capture_output=True, text=True, encoding="utf-8", timeout=90,
    )
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if result.returncode or not events or events[-1]["event"] != "preview":
        raise RuntimeError(f"Metadata worker failed: {events}")
    tracks = events[-1]["tracks"]
    if len(tracks) != 1 or tracks[0]["url"] != URL or not tracks[0]["title"]:
        raise RuntimeError("Unexpected public track metadata")
    print("Public track metadata retrieved without personal login or audio download.")


if __name__ == "__main__":
    main()
