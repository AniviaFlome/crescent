"""File translation sources (Luna filetrans parity). Stdlib only.

Formats: .txt (lines), .json (dict -> ts_*.json), .lrc, .srt, .vtt.
Each yields (key, text) pairs; callers translate text and write back
with luna_* / ts_* naming.
"""
from __future__ import annotations

import json
import re
from pathlib import Path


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
                     keep_origin: bool = True) -> Path:
    """Write luna_*/ts_* output next to the input. Returns output path."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        out_path = path.parent / f"ts_{path.name}"
        data = {k: v for k, v in pairs}
        out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        return out_path
    out_path = path.parent / f"luna_{path.name}"
    if suffix == ".txt":
        out_path.write_text("\n".join(v for _, v in pairs), encoding="utf-8")
    elif suffix == ".lrc":
        out_path.write_text("\n".join(v for _, v in pairs), encoding="utf-8")
    elif suffix in (".srt", ".vtt"):
        # Re-emit cues; keep simple (no timestamps preserved beyond order).
        lines: list[str] = []
        for i, (_, v) in enumerate(pairs, 1):
            lines.append(str(i))
            lines.append(v)
            lines.append("")
        out_path.write_text("\n".join(lines), encoding="utf-8")
    else:
        out_path.write_text("\n".join(v for _, v in pairs), encoding="utf-8")
    return out_path
