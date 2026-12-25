"""Read and write the files on the data branch (see docs/data-schema.md)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from ferry_check.models import Schedule

SCHEDULES = "schedules.json"
CHANGES = "changes.json"
HISTORY_DIR = "history"
MAX_CHANGES = 100
# Volatile fields that alone do not justify a new commit.
_VOLATILE = ("generated_at", "fetched_at", "last_run", "last_success_at", "last_changed_at")


class DataStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _read(self, name: str, default):
        path = self.root / name
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return default

    def _write(self, name: str, data) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def load_snapshot(self) -> dict | None:
        return self._read(SCHEDULES, None)

    def load_schedules(self) -> list[Schedule]:
        snap = self.load_snapshot() or {}
        return [Schedule.from_dict(s) for s in snap.get("schedules", [])]

    def needs_write(self, snapshot: dict, heartbeat: timedelta | None = None) -> bool:
        """True if the scraped content changed (timestamps ignored).

        With a ``heartbeat``, also True once the stored copy is at least that old.
        """
        old = self.load_snapshot()
        if old is None:
            return True
        if _strip(old) != _strip(snapshot):
            return True
        if not heartbeat:
            return False
        try:
            age = datetime.fromisoformat(snapshot["generated_at"]) - datetime.fromisoformat(old["generated_at"])
        except (KeyError, TypeError, ValueError):
            return True
        return age >= heartbeat

    def save_snapshot(self, snapshot: dict) -> None:
        self._write(SCHEDULES, snapshot)

    def append_event(self, event: dict) -> None:
        changes = self._read(CHANGES, [])
        self._write(CHANGES, ([event] + changes)[:MAX_CHANGES])
        month = event["at"][:7]
        path = self.root / HISTORY_DIR / f"{month}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")

    def ensure_files(self) -> None:
        if not (self.root / CHANGES).exists():
            self._write(CHANGES, [])


def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in _VOLATILE}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj
