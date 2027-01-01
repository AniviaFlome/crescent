"""Loopback-aware HTTP opening tests."""
from __future__ import annotations

import http.server
import json
import threading
import urllib.request
from pathlib import Path

import pytest

from crescent import net
from crescent.anki import connect


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        body = json.dumps({"result": 6, "error": None}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def local_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2)


def _set_bogus_proxy(monkeypatch):
    for key in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy",
                "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(key, "http://127.0.0.1:9")
    for key in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(key, raising=False)


def test_loopback_urlopen_bypasses_http_proxy(monkeypatch, local_server):
    _set_bogus_proxy(monkeypatch)
    req = urllib.request.Request(local_server + "/")
    with net.urlopen(req, timeout=5) as resp:
        assert resp.read() == b"ok"
    # AnkiConnect defaults to loopback and must ignore the ambient proxy too.
    assert connect.invoke("version", host=local_server)["result"] == 6


def test_non_loopback_urlopen_keeps_urllib_proxy_path(monkeypatch):
    seen = []

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"remote"

    def fake_urlopen(req, timeout=None):
        seen.append((req.full_url, timeout))
        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    req = urllib.request.Request("https://example.com/api")
    with net.urlopen(req, timeout=7.5) as resp:
        assert resp.read() == b"remote"
    assert seen == [("https://example.com/api", 7.5)]


def test_is_loopback_host_and_url():
    for host in ("localhost", "LOCALHOST", "foo.localhost", "127.0.0.1",
                 "127.8.9.10", "::1", "[::1]", "::ffff:127.0.0.1"):
        assert net.is_loopback_host(host), host
    for host in ("", "example.com", "10.0.0.1", "0.0.0.0",
                 "192.168.1.5", "localhost.evil.com"):
        assert not net.is_loopback_host(host), host
    assert net.is_loopback_url("http://[::1]:8080/x")
    assert net.is_loopback_url("http://localhost:11434/api/tags")
    assert not net.is_loopback_url("https://api.openai.com/v1")


def test_loopback_capable_modules_route_through_net_helper():
    root = Path(__file__).resolve().parents[1] / "src" / "crescent"
    for rel in (
        "translate/ollama.py",
        "translate/openai_compat.py",
        "translate/llamacpp.py",
        "translate/libre.py",
        "translate/lingva.py",
        "anki/connect.py",
        "ui/worker/helpers.py",
        "hook/cdp_backend.py",
    ):
        src = (root / rel).read_text(encoding="utf-8")
        assert "urllib.request.urlopen" not in src, rel
        assert "net.urlopen" in src, rel
