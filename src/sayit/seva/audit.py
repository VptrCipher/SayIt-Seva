"""Local JSONL event log.

Records what happened (step, field, status), never what was said: no audio, no
transcripts, no names, no full Aadhaar or phone numbers.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path

from .privacy import scrub
from .storage import data_dir

_ALLOWED = ("event", "step", "field", "status", "detail")


class AuditLog:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "audit.jsonl"
        self._lock = threading.Lock()

    def log(self, event: str, **values) -> None:
        entry = {"timestamp": dt.datetime.now().isoformat(timespec="seconds")}
        values["event"] = event
        for key in _ALLOWED:
            if values.get(key) is not None:
                entry[key] = scrub(str(values[key]))
        with self._lock, self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def tail(self, count: int = 100) -> list[dict]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()[-count:]
        return [json.loads(line) for line in lines if line.strip()]
