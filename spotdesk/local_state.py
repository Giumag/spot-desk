"""Explicit local defaults, named layouts and bounded terminal audio history."""
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QSettings

from spotdesk.audio import audio_options
from spotdesk.paths import available_presets


DEFAULT_LAYOUT = dict(audio_format="mp3", bitrate="auto", preset="auto",
                      filename="auto", numbering="auto", all_artists=False,
                      split_compilations=False)
HISTORY_LIMIT = 200
PRESET_LIMIT = 50
STATES = ("Completed", "Verified and skipped", "Failed before publication",
          "Outcome unconfirmed", "Not attempted", "No start confirmed")


def validated_layout(value):
    if not isinstance(value, dict) or set(value) != set(DEFAULT_LAYOUT):
        raise ValueError("Invalid layout")
    audio_options(value["audio_format"], value["bitrate"])
    if value["preset"] not in available_presets("playlist"):
        raise ValueError("Invalid folder preset")
    if value["filename"] not in ("auto", "title", "artist-title", "number-title", "number-artist-title"):
        raise ValueError("Invalid file name")
    if value["numbering"] not in ("auto", "album", "playlist", "none"):
        raise ValueError("Invalid numbering")
    if any(type(value[key]) is not bool for key in ("all_artists", "split_compilations")):
        raise ValueError("Invalid layout flags")
    return dict(value)


def validated_defaults(value):
    if not isinstance(value, dict) or set(value) != {"destination", "layout"}:
        raise ValueError("Invalid defaults")
    destination = value["destination"]
    if (not isinstance(destination, str) or not destination or len(destination) > 4096
            or "\0" in destination or not Path(destination).is_absolute()):
        raise ValueError("Choose an absolute destination folder")
    return dict(destination=destination, layout=validated_layout(value["layout"]))


def preset_name(value):
    if not isinstance(value, str):
        raise ValueError("Invalid preset name")
    value = value.strip()
    if not value or len(value) > 80 or any(not c.isprintable() for c in value):
        raise ValueError("Enter a preset name (1–80 printable characters)")
    return value


def validated_history(value):
    if not isinstance(value, dict) or set(value) != {"at", "title", "outcome", "seconds", "counts"}:
        raise ValueError("Invalid history record")
    if not isinstance(value["at"], str) or len(value["at"]) > 40:
        raise ValueError("Invalid date")
    stamp = datetime.fromisoformat(value["at"])
    if stamp.tzinfo is None or stamp.utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError("History timestamp must be UTC")
    if not isinstance(value["title"], str) or not value["title"] or len(value["title"]) > 200:
        raise ValueError("Invalid title")
    if value["outcome"] not in ("completed", "skipped", "failed", "cancelled"):
        raise ValueError("Invalid outcome")
    if type(value["seconds"]) is not int or value["seconds"] < 0:
        raise ValueError("Invalid duration")
    counts = value["counts"]
    if (not isinstance(counts, dict) or set(counts) != set(STATES)
            or any(type(n) is not int or n < 0 for n in counts.values())
            or sum(counts.values()) == 0):
        raise ValueError("Invalid counts")
    return dict(value, counts=dict(counts))


class LocalState:
    def __init__(self, settings):
        self.settings = settings
        self.settings.setFallbacksEnabled(False)

    def _sync(self):
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            raise OSError("Local settings could not be synchronized")

    def _read(self, key, fallback):
        raw = self.settings.value(key)
        if not isinstance(raw, str):
            return fallback
        try:
            return json.loads(raw)
        except (ValueError, RecursionError):
            return fallback

    def _write(self, key, value):
        self.settings.setValue(key, json.dumps(value, ensure_ascii=True, allow_nan=False))
        self._sync()

    def language(self):
        self._sync()
        value = self.settings.value("language")
        return value if value in ("system", "en", "it") else "system"

    def save_language(self, value):
        if value not in ("system", "en", "it"):
            raise ValueError("Invalid language")
        self.settings.setValue("language", value)
        self._sync()

    def defaults(self):
        self._sync()
        try:
            return validated_defaults(self._read("defaults", None))
        except (ValueError, TypeError):
            return None

    def save_defaults(self, value):
        self._write("defaults", validated_defaults(value))

    def clear_defaults(self):
        self.settings.remove("defaults")
        self._sync()

    def presets(self):
        self._sync()
        raw = self._read("presets", {})
        result = {}
        if isinstance(raw, dict):
            for name, value in raw.items():
                try:
                    if preset_name(name) == name:
                        result[name] = validated_layout(value)
                except (ValueError, TypeError):
                    continue
        return result

    def save_preset(self, name, layout, *, replace=False):
        name = preset_name(name)
        presets = self.presets()
        if name in presets and not replace:
            raise ValueError("Preset already exists")
        if name not in presets and len(presets) >= PRESET_LIMIT:
            raise ValueError("Remove a preset before saving another")
        presets[name] = validated_layout(layout)
        self._write("presets", presets)

    def remove_preset(self, name):
        presets = self.presets()
        if name not in presets:
            raise ValueError("Preset no longer exists")
        del presets[name]
        self._write("presets", presets)

    def _history_entries(self):
        self._sync()
        entries = []
        self.settings.beginGroup("history")
        try:
            for key in self.settings.childKeys():
                try:
                    value = validated_history(self._read(key, None))
                    entries.append((key, value))
                except (ValueError, TypeError, OverflowError):
                    continue
        finally:
            self.settings.endGroup()
        return sorted(entries, key=lambda pair: datetime.fromisoformat(pair[1]["at"]), reverse=True)

    def history(self):
        return [value for _, value in self._history_entries()[:HISTORY_LIMIT]]

    def record(self, summary, seconds):
        value = validated_history(dict(summary, seconds=seconds,
            at=datetime.now(timezone.utc).isoformat(timespec="microseconds")))
        self._write("history/" + uuid4().hex, value)
        for key, _ in self._history_entries()[HISTORY_LIMIT:]:
            self.settings.remove("history/" + key)
        self._sync()

    def clear_history(self):
        self.settings.remove("history")
        self._sync()
