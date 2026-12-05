"""Atomic cleanup intents, persisted before deleting state/transition settings."""

from __future__ import annotations

import json
from pathlib import Path

from ...utils.atomic_file import write_text_atomically
from ..exceptions import ConfigLoadError, ConfigSaveError
from .models import normalize_state_key


class GifCleanupJournal:
    """Single-process recovery log; entries are identities, never filesystem paths."""

    def __init__(self, config_path: Path):
        self.config_path = config_path
        self._entries: dict[str, set[str]] = {"state": set(), "transition": set()}
        try:
            raw = config_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        except (OSError, UnicodeError) as exc:
            raise ConfigLoadError(str(config_path), str(exc)) from exc
        try:
            data = json.loads(raw)
            if (
                not isinstance(data, dict)
                or type(data.get("version")) is not int
                or data["version"] != 1
            ):
                raise ValueError("Unsupported cleanup journal version")
            for kind in self._entries:
                keys = data[kind]
                if not isinstance(keys, list) or any(
                    not isinstance(key, str) or not key or key != normalize_state_key(key)
                    for key in keys
                ):
                    raise ValueError(f"Invalid cleanup identities: {kind}")
                self._entries[kind] = set(keys)
        except (ValueError, KeyError, TypeError) as exc:
            raise ConfigLoadError(str(config_path), str(exc)) from exc

    def entries(self, kind: str) -> frozenset[str]:
        return frozenset(self._entries[kind])

    def add(self, kind: str, key: str) -> None:
        self._update(kind, normalize_state_key(key), True)

    def discard(self, kind: str, key: str) -> None:
        self._update(kind, normalize_state_key(key), False)

    def _update(self, kind: str, key: str, present: bool) -> None:
        if (key in self._entries[kind]) == present:
            return
        candidate = {name: set(keys) for name, keys in self._entries.items()}
        if present:
            candidate[kind].add(key)
        else:
            candidate[kind].discard(key)
        data = {"version": 1, **{name: sorted(keys) for name, keys in candidate.items()}}
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomically(self.config_path, json.dumps(data, ensure_ascii=False, indent=2))
        except OSError as exc:
            raise ConfigSaveError(str(self.config_path), str(exc)) from exc
        self._entries = candidate
