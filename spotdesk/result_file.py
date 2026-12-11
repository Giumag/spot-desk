"""Read-only references to confirmed audio results, not authorization to write."""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import unicodedata

from spotdesk.duplicates import unchanged_existing_audio
from spotdesk.publication import Destination, _file_snapshot, _valid_stat_tuple


@dataclass(frozen=True)
class ResultFile:
    destination: Destination
    relative: Path
    snapshot: tuple

    def checked_path(self):
        """Refuse changed/missing/redirected results immediately before opening."""
        try:
            self.destination.check()
            if not unchanged_existing_audio(self.destination.root, self.relative, self.snapshot,
                                            audio_format=self.relative.suffix[1:]):
                return None
            self.destination.check()
            return self.destination.root / self.relative
        except (OSError, ValueError, RuntimeError, TypeError):
            return None


def confirmed_result(destination, expected, actual, snapshot, *, published=False):
    """Match the confirmed plan and file evidence; unavailable references are harmless.

    Rename may change ctime, so after native publication compare file identity,
    size and mtime with the staged evidence, then retain the new full snapshot.
    """
    try:
        expected, actual = Path(expected), Path(actual)
        normalized = lambda path: tuple(unicodedata.normalize("NFC", p) for p in path.parts)
        if (expected.anchor or actual.anchor or PureWindowsPath(str(actual)).anchor
                or not actual.parts or any(p in {".", ".."} or "\\" in p or ":" in p for p in actual.parts)
                or normalized(expected) != normalized(actual) or not _valid_stat_tuple(snapshot, 6)):
            return None
        destination.check()
        if published:
            current = _file_snapshot((destination.root / actual).lstat())
            if current[:4] != tuple(snapshot)[:4]:
                return None
            snapshot = current
        reference = ResultFile(destination, actual, tuple(snapshot))
        return reference if reference.checked_path() is not None else None
    except (OSError, ValueError, RuntimeError, TypeError, KeyError):
        return None


def playlist_result(payload, index, evidence):
    """Accept only a result for the confirmed playlist entry and root."""
    try:
        if type(index) is not int or index < 0 or not isinstance(evidence, dict):
            return None
        destination = Destination(Path(payload["root"]), tuple(payload["identity"]))
        return confirmed_result(destination, payload["entries"][index]["relative"],
                                evidence["relative"], evidence["snapshot"])
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, IndexError):
        return None
