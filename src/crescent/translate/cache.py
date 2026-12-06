"""Two-layer translation cache (Luna basetrans parity). Stdlib only.

- Memory: per-process dict keyed by (provider, src, dst, text).
- Disk: sqlite cache/<name>.sqlite via a single table, write-through.
"""
from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from pathlib import Path


def _key(provider: str, src: str, dst: str, text: str) -> str:
    h = hashlib.md5(f"{provider}\x00{src}\x00{dst}\x00{text}".encode()).hexdigest()
    return h


class TranslationCache:
    def __init__(self, cache_dir: Path | None = None, memory_limit: int = 2000):
        self.memory: dict[str, str] = {}
        self.memory_limit = max(100, int(memory_limit))
        self.dir = cache_dir
        self._lock = threading.Lock()
        self._db: sqlite3.Connection | None = None
        if cache_dir is not None:
            conn: sqlite3.Connection | None = None
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(cache_dir / "trans_cache.sqlite"),
                                       check_same_thread=False)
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
                return self.memory[k]
            if self._db is None:
                return None
            try:
                row = self._db.execute("SELECT dst_text FROM t WHERE k=?", (k,)).fetchone()
                if row:
                    self._store_mem(k, str(row[0]))
                    return str(row[0])
            except Exception:
                return None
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
                self._db.commit()
            except Exception:
                pass

    def _store_mem(self, k: str, v: str) -> None:
        if len(self.memory) >= self.memory_limit:
            # drop oldest quarter (dict preserves insertion order)
            drop = len(self.memory) // 4 or 1
            for old in list(self.memory)[:drop]:
                del self.memory[old]
        self.memory[k] = v

    def close(self) -> None:
        with self._lock:
            try:
                if self._db is not None:
                    self._db.close()
            except Exception:
                pass
            self._db = None
