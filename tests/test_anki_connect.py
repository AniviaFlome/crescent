"""AnkiConnect contract: the error envelope must surface, not vanish.

AnkiConnect answers failures with HTTP 200 + {"result": null, "error": "..."}
(e.g. "deck was not found"). invoke() used to return that dict as success,
so sendToAnki toasted "Sent to Anki" for notes that were never created.
"""
import json

import pytest

from crescent.anki import connect


class _FakeResp:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _patch_urlopen(monkeypatch, payload):
    import urllib.request

    def fake(req, timeout=None):  # noqa: ARG001
        return _FakeResp(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)


def test_add_note_success(monkeypatch):
    _patch_urlopen(monkeypatch, {"result": 1498938935, "error": None})
    out = connect.add_note(deck="Default", front="犬", back="dog")
    assert out["result"] == 1498938935


def test_add_note_surfaces_anki_error(monkeypatch):
    _patch_urlopen(monkeypatch, {"result": None, "error": "deck was not found"})
    with pytest.raises(RuntimeError, match="deck was not found"):
        connect.add_note(deck="Nope", front="犬", back="dog")
