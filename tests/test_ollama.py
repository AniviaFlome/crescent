import io
import json

from crescent.translate.ollama import _post_generate


class _Resp:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode()

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_post_generate_strips_dst_prefix(monkeypatch):
    import urllib.request as U

    def fake_urlopen(req, timeout=None):
        return _Resp({"response": "English: Objection!"})

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    out = _post_generate("http://x", "m", "prompt", 64, 5.0, "English")
    assert out == "Objection!"


def test_post_generate_strips_prompt_echo(monkeypatch):
    import urllib.request as U

    def fake_urlopen(req, timeout=None):
        return _Resp({"response": "prompt-RESPONSE"})

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    assert _post_generate("http://x", "m", "prompt", 64, 5.0) == "-RESPONSE"
