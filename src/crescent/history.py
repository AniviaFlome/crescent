"""Translation history store (in-memory + JSONL persistence). Stdlib only."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .atomicio import atomic_write_text
from .config import config_dir


@dataclass
class HistoryEntry:
    src: str
    dst: str
    provider: str
    ocr_engine: str = ""
    # Total pipeline ms for this line (0 = unknown, e.g. clipboard input).
    latency_ms: int = 0
    t: float = field(default_factory=time.time)


class History:
    def __init__(self, limit: int = 200):
        self.limit = limit
        self.entries: list[HistoryEntry] = []

    def add(self, src: str, dst: str, provider: str, ocr_engine: str = "",
            latency_ms: int = 0) -> HistoryEntry | None:
        src = (src or "").strip()
        dst = (dst or "").strip()
        if not src or not dst:
            return None
        if self.entries and self.entries[-1].src == src:
            return None  # dedupe consecutive typewriter repeats
        e = HistoryEntry(src=src, dst=dst, provider=provider, ocr_engine=ocr_engine,
                         latency_ms=int(latency_ms or 0))
        self.entries.append(e)
        if len(self.entries) > self.limit:
            self.entries = self.entries[-self.limit:]
        return e

    def last(self) -> HistoryEntry | None:
        return self.entries[-1] if self.entries else None

    def clear(self) -> None:
        self.entries.clear()

    def path(self) -> Path:
        return config_dir() / "history.jsonl"

    def save(self) -> None:
        try:
            # Atomic + 0600: a crash mid-save can never truncate the
            # history file, which load() would then silently drop.
            atomic_write_text(self.path(), "".join(
                json.dumps(asdict(e), ensure_ascii=False) + "\n"
                for e in self.entries[-self.limit:]))
        except Exception:
            pass

    def load(self) -> None:
        p = self.path()
        if not p.exists():
            return
        try:
            raw_lines = p.read_text(encoding="utf-8").splitlines()
        except Exception:
            return
        loaded: list[HistoryEntry] = []
        for line in raw_lines:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
                if not isinstance(d, dict):
                    continue
                loaded.append(HistoryEntry(
                    src=str(d.get("src", "")), dst=str(d.get("dst", "")),
                    provider=str(d.get("provider", "")),
                    ocr_engine=str(d.get("ocr_engine", "")),
                    latency_ms=int(d.get("latency_ms", 0) or 0),
                    t=float(d.get("t", 0.0))))
            except Exception:
                continue
        self.entries = loaded[-self.limit:] if self.limit > 0 else loaded
