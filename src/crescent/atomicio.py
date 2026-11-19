"""Atomic, permission-safe file writes. Stdlib only.

Every persisted store (config.json — which carries API keys — profiles,
history) is written to a sibling temp file, fsynced, then renamed over
the destination: a crash mid-write can never leave a truncated or
half-written JSON store behind, and ``os.replace`` swaps the directory
entry atomically. Temp files are created by ``mkstemp`` with 0600
permissions, so secrets are never exposed to group/other users — and
never exist at looser permissions even briefly.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def atomic_write_bytes(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Atomically replace ``path`` with ``data`` at file mode ``mode``.

    Either the old file or the new one exists afterwards — never a
    partial write, never a leftover temp file.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        # os.fdopen takes fd ownership: any failure below still closes it.
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_write_text(path: Path, text: str, mode: int = 0o600) -> None:
    atomic_write_bytes(path, text.encode("utf-8"), mode)


def atomic_write_json(path: Path, obj, mode: int = 0o600) -> None:
    atomic_write_text(path, json.dumps(obj, indent=2, ensure_ascii=False), mode)
