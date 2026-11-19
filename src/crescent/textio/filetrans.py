"""File translation sources (Luna filetrans parity). Stdlib only.

Formats: .txt (lines), .json (dict -> ts_*.json), .lrc, .srt, .vtt.
Each yields (key, text) pairs; callers translate text and write back
with luna_* / ts_* naming.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile


def iter_file_texts(path: Path) -> list[tuple[str, str]]:
    suffix = path.suffix.lower()
    raw = path.read_text(encoding="utf-8", errors="ignore")
    if suffix == ".txt":
        return [(str(i), ln) for i, ln in enumerate(raw.splitlines()) if ln.strip()]
    if suffix == ".json":
        try:
            data = json.loads(raw)
        except Exception:
            return []
        if isinstance(data, dict):
            out = []
            for k, v in data.items():
                if isinstance(v, str) and v.strip():
                    out.append((str(k), v))
            return out
        if isinstance(data, list):
            return [(str(i), str(v)) for i, v in enumerate(data) if str(v).strip()]
        return []
    if suffix == ".lrc":
        out = []
        for i, line in enumerate(raw.splitlines()):
            m = re.sub(r"^\[.*?\]", "", line).strip()
            if m:
                out.append((str(i), m))
        return out
    if suffix in (".srt", ".vtt"):
        # Cue text lines: skip indices, timestamps, WEBVTT header.
        out = []
        idx = 0
        for line in raw.splitlines():
            s = line.strip()
            if not s or s.upper() == "WEBVTT":
                continue
            if re.match(r"^\d+$", s):
                continue
            if "-->" in s:
                continue
            out.append((str(idx), s))
            idx += 1
        return out
    # Fallback: treat as plain text lines.
    return [(str(i), ln) for i, ln in enumerate(raw.splitlines()) if ln.strip()]


def write_translated(path: Path, pairs: list[tuple[str, str]],
                     keep_origin: bool = True, *,
                     commit: Callable[[Path, Path], bool] | None = None) -> Path | None:
    """Stage luna_*/ts_* output, then atomically replace the destination.

    An optional commit callback coordinates replacement with cancellation:
    it must replace the temporary file and return True, or return False to
    cancel without touching the destination. None is returned on cancellation.
    """
    suffix = path.suffix.lower()
    prefix = "ts_" if suffix == ".json" else "luna_"
    out_path = path.parent / f"{prefix}{path.name}"
    if suffix == ".json":
        content = json.dumps({k: v for k, v in pairs}, ensure_ascii=False, indent=2)
    elif suffix in (".srt", ".vtt"):
        # Re-emit cues; keep simple (no timestamps preserved beyond order).
        lines: list[str] = []
        for i, (_, v) in enumerate(pairs, 1):
            lines.append(str(i))
            lines.append(v)
            lines.append("")
        content = "\n".join(lines)
    else:
        content = "\n".join(v for _, v in pairs)

    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=out_path.parent,
                                prefix=f".{out_path.name}.", suffix=".tmp",
                                delete=False) as f:
            temporary = Path(f.name)
            f.write(content)
        # All writing, flushing and closing must succeed before commit.
        if commit is None:
            temporary.replace(out_path)
        elif not commit(temporary, out_path):
            return None
        return out_path
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
