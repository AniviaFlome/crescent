"""Jisho.org dictionary lookup (no key). Stdlib urllib."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request


def lookup(word: str, timeout: float = 10.0) -> list[dict]:
    """Return [{reading, meanings[], parts}] for a JP/EN word."""
    word = (word or "").strip()
    if not word:
        return []
    url = "https://jisho.org/api/v1/search/words?keyword=" + urllib.parse.quote(word)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    out: list[dict] = []
    for entry in (data.get("data") or [])[:5]:
        try:
            jp = (entry.get("japanese") or [{}])[0]
            senses = entry.get("senses") or []
            meanings: list[str] = []
            parts: list[str] = []
            for s in senses[:3]:
                defs = s.get("english_definitions") or []
                if defs:
                    meanings.append("; ".join(defs[:3]))
                pos = s.get("parts_of_speech") or []
                if pos:
                    parts.append(", ".join(pos[:2]))
            out.append({
                "word": str(jp.get("word") or jp.get("reading") or word),
                "reading": str(jp.get("reading") or ""),
                "meanings": meanings[:3],
                "parts": parts[:2],
            })
        except Exception:
            continue
    return out
