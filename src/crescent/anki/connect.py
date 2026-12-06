"""AnkiConnect client (Anki must run with AnkiConnect add-on). Stdlib urllib."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request


def invoke(action: str, params: dict | None = None,
           host: str = "http://127.0.0.1:8765", version: int = 6,
           timeout: float = 10.0):
    clean_host = str(host or "").strip()
    parsed = urllib.parse.urlparse(clean_host)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"invalid AnkiConnect host URL (must be http:// or https://): {host!r}")
    payload = {"action": action, "version": version, "params": params or {}}
    body = json.dumps(payload).encode()
    req = urllib.request.Request(clean_host, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read().decode("utf-8"))
    # AnkiConnect reports failures as HTTP 200 + {"error": "..."}: surface
    # them instead of letting callers treat a dropped note as success.
    if isinstance(out, dict) and out.get("error"):
        raise RuntimeError(f"AnkiConnect error: {out['error']}")
    return out


def add_note(deck: str = "Default", model: str = "Basic",
             front: str = "", back: str = "", tags: list[str] | None = None,
             host: str = "http://127.0.0.1:8765") -> dict:
    return invoke("addNote", {
        "note": {
            "deckName": deck,
            "modelName": model,
            "fields": {"Front": front, "Back": back},
            "tags": tags or ["crescent"],
        }}, host=host)
