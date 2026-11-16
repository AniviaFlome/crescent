"""AnkiConnect client (Anki must run with AnkiConnect add-on). Stdlib urllib."""
from __future__ import annotations

import json
import urllib.request


def invoke(action: str, params: dict | None = None,
           host: str = "http://127.0.0.1:8765", version: int = 6,
           timeout: float = 10.0):
    payload = {"action": action, "version": version, "params": params or {}}
    body = json.dumps(payload).encode()
    req = urllib.request.Request(host, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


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
