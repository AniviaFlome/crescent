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
    # Languages let history edits write a correctly-scoped TM override.
    src_lang: str = ""
    dst_lang: str = ""
    edited: bool = False


class History:
    def __init__(self, limit: int = 200):
        self.limit = limit
        self.entries: list[HistoryEntry] = []

    def add(self, src: str, dst: str, provider: str, ocr_engine: str = "",
            latency_ms: int = 0, src_lang: str = "",
            dst_lang: str = "", edited: bool = False) -> HistoryEntry | None:
        src = (src or "").strip()
        dst = (dst or "").strip()
        if not src or not dst:
            return None
        if self.entries and self.entries[-1].src == src:
            return None  # dedupe consecutive typewriter repeats
        e = HistoryEntry(src=src, dst=dst, provider=provider, ocr_engine=ocr_engine,
                         latency_ms=int(latency_ms or 0),
                         src_lang=str(src_lang or ""), dst_lang=str(dst_lang or ""),
                         edited=bool(edited))
        self.entries.append(e)
        if len(self.entries) > self.limit:
            self.entries = self.entries[-self.limit:]
        return e

    def last(self) -> HistoryEntry | None:
        return self.entries[-1] if self.entries else None

    def _entry_for(self, selector) -> HistoryEntry | None:
        if isinstance(selector, int):
            try:
                if -len(self.entries) <= selector < len(self.entries):
                    return self.entries[selector]
            except Exception:
                return None
            return None
        if isinstance(selector, HistoryEntry):
            for entry in self.entries:
                if entry is selector:
                    return entry
            return None
        return None

    def update(self, selector, dst: str | None = None, *,
               src: str | None = None, provider: str | None = None,
               ocr_engine: str | None = None, latency_ms: int | None = None,
               src_lang: str | None = None, dst_lang: str | None = None,
               edited: bool | None = None) -> HistoryEntry | None:
        """Update a history line by index/entry; returns None if invalid."""
        entry = self._entry_for(selector)
        if entry is None:
            return None
        if dst is not None:
            clean = str(dst).strip()
            if not clean:
                return None
            entry.dst = clean
        if src is not None:
            clean_src = str(src).strip()
            if not clean_src:
                return None
            entry.src = clean_src
        if provider is not None:
            entry.provider = str(provider)
        if ocr_engine is not None:
            entry.ocr_engine = str(ocr_engine)
        if latency_ms is not None:
            entry.latency_ms = max(0, int(latency_ms))
        if src_lang is not None:
            entry.src_lang = str(src_lang or "")
        if dst_lang is not None:
            entry.dst_lang = str(dst_lang or "")
        if edited is not None:
            entry.edited = bool(edited)
        return entry

    def update_entry(self, selector, dst: str | None = None, **kwargs):
        """Alias for update() used by callers that prefer an explicit name."""
        return self.update(selector, dst, **kwargs)

    def set_override(self, selector, dst: str, memory, *,
                     src_lang: str | None = None,
                     dst_lang: str | None = None,
                     provider: str = "memory",
                     note: str = "history override",
                     save: bool = False) -> HistoryEntry | None:
        """Store/update a TM override for a line and update its history row."""
        entry = self._entry_for(selector)
        if entry is None:
            return None
        clean = str(dst or "").strip()
        if not clean:
            return None
        sl = str(src_lang if src_lang is not None else entry.src_lang or "")
        dl = str(dst_lang if dst_lang is not None else entry.dst_lang or "")
        if memory is not None and sl and dl:
            try:
                stored = memory.add(sl, dl, entry.src, clean,
                                    provider=provider, note=note)
            except Exception:
                stored = None
            if stored is None:
                return None
        entry.dst = clean
        entry.provider = provider
        if src_lang is not None:
            entry.src_lang = str(src_lang or "")
        if dst_lang is not None:
            entry.dst_lang = str(dst_lang or "")
        entry.edited = True
        if save:
            self.save()
        return entry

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
                    t=float(d.get("t", 0.0)),
                    src_lang=str(d.get("src_lang", "") or ""),
                    dst_lang=str(d.get("dst_lang", "") or ""),
                    edited=bool(d.get("edited", False))))
            except Exception:
                continue
        self.entries = loaded[-self.limit:] if self.limit > 0 else loaded
