"""Conservative retry selection for an explicitly failed playlist download."""
from copy import deepcopy

from spotdesk.publication import _valid_stat_tuple


_CONTEXT = ("root", "identity", "playlist_url", "state_dir", "playlist_name",
            "layout", "bitrate", "ffmpeg")


def failed_track(payload, result, counts):
    """Validate terminal evidence against the confirmed, immutable update."""
    try:
        if result.get("event") != "error" or result.get("code") != "playlist_download_failed":
            return None
        if payload["operation"] != "update":
            return None
        entries = payload["entries"]
        index = result["failed_index"]
        selected = payload["selected"]
        if type(index) is not int or index not in selected:
            return None
        first_indices = {}
        for row in sorted(selected):
            first_indices.setdefault(entries[row]["url"], row)
        url = entries[index]["url"]
        if (result["failed_url"] != url or first_indices[url] != index
                or entries[index]["state"] != "missing"):
            return None
        completed, skipped = result["completed"], result["skipped"]
        remaining = result["not_attempted"]
        if (any(type(n) is not int or n < 0 for n in (completed, skipped, remaining))
                or (completed, skipped) != counts
                or completed + skipped != list(first_indices).index(url)
                or remaining != len(first_indices) - completed - skipped - 1):
            return None
        identity = result["scope_identity"]
        if (not _valid_stat_tuple(identity, 2)
                or payload["scope_identity"] is not None and payload["scope_identity"] != identity):
            return None
        return dict(context=deepcopy({key: payload[key] for key in _CONTEXT}),
                    folder=payload["folder"], scope_identity=list(identity),
                    url=url, relative=entries[index]["relative"],
                    completed=completed, skipped=skipped, not_attempted=remaining)
    except (TypeError, KeyError, IndexError, ValueError):
        return None


def retry_index(failure, payload, scope, entries):
    """Find only the failed URL after an independent, fresh protected analysis."""
    if failure is None or payload is None or scope is None:
        return None
    try:
        if (payload["operation"] != "plan"
                or any(payload[key] != failure["context"][key] for key in _CONTEXT)
                or scope["folder"] != failure["folder"]
                or scope["scope_identity"] != failure["scope_identity"]
                or len(entries) != len(payload["tracks"])
                or any(entry is None for entry in entries)):
            return None
        matching = [i for i, entry in enumerate(entries) if entry["url"] == failure["url"]]
        if not matching or any(entries[i]["state"] != "missing"
                               or entries[i]["relative"] != failure["relative"] for i in matching):
            return None
        return matching[0]
    except (TypeError, KeyError, IndexError):
        return None
