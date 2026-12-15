"""Two-layer translation cache (memory LRU + SQLite/WAL).

Keys use schema v2 (SHA-256 over a canonical JSON tuple).  v1 entries are
intentionally ignored: the cache is disposable and v1 could not represent
context/prompt-scoped provider keys.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from collections import OrderedDict
from pathlib import Path

KEY_SCHEMA_VERSION = 2


def _key(provider: str, src: str, dst: str, text: str) -> str:
    payload = json.dumps(
        {"v": KEY_SCHEMA_VERSION, "provider": provider, "src": src, "dst": dst, "text": text},
        ensure_ascii=False, separators=(",", ":"), sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class TranslationCache:
    def __init__(self, cache_dir: Path | None = None, memory_limit: int = 2000,
                 commit_every: int = 1):
        self.memory: OrderedDict[str, str] = OrderedDict()
        self.memory_limit = max(100, int(memory_limit))
        self.commit_every = max(1, int(commit_every))
        self.dir = cache_dir
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = None
        self._pending = 0
        self._hits = 0
        self._misses = 0
        if cache_dir is not None:
            conn: sqlite3.Connection | None = None
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(cache_dir / "trans_cache.sqlite"),
                                       check_same_thread=False)
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
                conn.execute("PRAGMA busy_timeout=5000")
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS t "
                    "(k TEXT PRIMARY KEY, provider TEXT, src TEXT, dst TEXT, "
                    " src_text TEXT, dst_text TEXT, t REAL)")
                conn.commit()
                self._db = conn
            except Exception:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                self._db = None

    def get(self, provider: str, src: str, dst: str, text: str) -> str | None:
        k = _key(provider, src, dst, text)
        with self._lock:
            if k in self.memory:
                self.memory.move_to_end(k)
                self._hits += 1
                return self.memory[k]
            if self._db is None:
                self._misses += 1
                return None
            try:
                row = self._db.execute("SELECT dst_text FROM t WHERE k=?", (k,)).fetchone()
                if row:
                    self._store_mem(k, str(row[0]))
                    self._hits += 1
                    return str(row[0])
            except Exception:
                pass
            self._misses += 1
            return None

    def put(self, provider: str, src: str, dst: str, src_text: str, dst_text: str) -> None:
        k = _key(provider, src, dst, src_text)
        with self._lock:
            self._store_mem(k, dst_text)
            if self._db is None:
                return
            try:
                self._db.execute(
                    "INSERT OR REPLACE INTO t (k, provider, src, dst, src_text, dst_text, t)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (k, provider, src, dst, src_text, dst_text, time.time()))
                self._pending += 1
                if self._pending >= self.commit_every:
                    self._db.commit()
                    self._pending = 0
            except Exception:
                pass

    def flush(self) -> None:
        with self._lock:
            if self._db is not None and self._pending:
                try:
                    self._db.commit()
                except Exception:
                    pass
                self._pending = 0

    def clear(self) -> None:
        """Drop all memory and disk entries."""
        with self._lock:
            self.memory.clear()
            self._hits = self._misses = 0
            self._pending = 0
            if self._db is not None:
                try:
                    self._db.execute("DELETE FROM t")
                    self._db.commit()
                except Exception:
                    pass

    def stats(self) -> dict:
        with self._lock:
            db_present = self._db is not None
            entries = None
            db_bytes = 0
            if self._db is not None:
                try:
                    row = self._db.execute("SELECT COUNT(*) FROM t").fetchone()
                    entries = int(row[0]) if row else 0
                except Exception:
                    entries = None
            if self.dir is not None:
                base = Path(self.dir) / "trans_cache.sqlite"
                for path in (base, Path(f"{base}-wal"), Path(f"{base}-shm")):
                    try:
                        db_bytes += path.stat().st_size
                    except OSError:
                        continue
            return {
                "memory_entries": len(self.memory),
                "memory_limit": self.memory_limit,
                "disk_entries": entries,
                "disk_present": db_present,
                "disk_bytes": db_bytes,
                "hits": self._hits,
                "misses": self._misses,
                "schema_version": KEY_SCHEMA_VERSION,
            }

    def _store_mem(self, k: str, v: str) -> None:
        if k in self.memory:
            self.memory.move_to_end(k)
        self.memory[k] = v
        while len(self.memory) > self.memory_limit:
            self.memory.popitem(last=False)

    def close(self) -> None:
        with self._lock:
            try:
                if self._db is not None and self._pending:
                    self._db.commit()
            except Exception:
                pass
            self._pending = 0
            try:
                if self._db is not None:
                    self._db.close()
            except Exception:
                pass
            self._db = None
