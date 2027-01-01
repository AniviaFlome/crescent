import json
import socket
import time

import pytest

from crescent.hook.cdp_backend import _WsClient
from crescent.hook.manager import HookManager
from crescent.hook.passive import (
    ClipboardWatchBackend,
    WebSocketHookBackend,
    origin_allowed,
)


def test_clipboard_watch_detects_changes_and_guards_self_copy():
    state = {"text": "initial"}
    got = []
    be = ClipboardWatchBackend(poll_ms=100, reader_fn=lambda: state["text"])
    st = be.attach("clipboard", got.append)
    assert st.attached is True
    try:
        # Self-copied text must be ignored
        be.ignore_text("Translated output")
        state["text"] = "Translated output"
        time.sleep(0.18)
        assert got == []

        # External game clipboard update must emit
        state["text"] = "新しいセリフが来た！"
        for _ in range(30):
            if got:
                break
            time.sleep(0.02)
        assert len(got) == 1
        assert got[0].text == "新しいセリフが来た！"
        assert got[0].thread_name == "Clipboard"
    finally:
        be.detach()
        assert not be.status.attached


def test_websocket_server_and_client_roundtrip():
    srv_got = []
    srv = WebSocketHookBackend(mode="server", url="ws://127.0.0.1:0")
    mgr = HookManager(backend=srv, flush_ms=0)
    mgr.set_callbacks(on_line=lambda t, s: srv_got.append((t.name, s)))
    st = mgr.start("")
    assert st.attached is True
    port = srv.bound_port
    assert port > 0
    try:
        client = _WsClient(f"ws://127.0.0.1:{port}/", timeout=3.0)
        try:
            client.send_text("プレーンテキストのセリフ")
            client.send_text(json.dumps({"thread": "Agent", "sentence": "JSONのセリフ"}))
            for _ in range(40):
                if len(mgr.threads()) >= 2:
                    break
                time.sleep(0.02)
            assert srv_got == [("WebSocket", "プレーンテキストのセリフ")]
            threads = {t.name: t for t in mgr.threads()}
            assert "WebSocket" in threads
            assert "Agent" in threads
            assert threads["Agent"].preview == "JSONのセリフ"
        finally:
            client.close()
    finally:
        mgr.stop()
        assert not srv.status.attached


def _raw_ws_request(port, *, origin=None, upgrade=True, version="13",
                    key="dGhlIHNhbXBsZSBub25jZQ=="):
    lines = ["GET / HTTP/1.1", "Host: 127.0.0.1"]
    if upgrade:
        lines += ["Upgrade: websocket", "Connection: Upgrade"]
    if version is not None:
        lines.append(f"Sec-WebSocket-Version: {version}")
    if key is not None:
        lines.append(f"Sec-WebSocket-Key: {key}")
    if origin is not None:
        lines.append(f"Origin: {origin}")
    sock = socket.create_connection(("127.0.0.1", port), timeout=2.0)
    sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("utf-8"))
    return sock


def _send_masked_text(sock, text):
    payload = text.encode("utf-8")
    mask = b"\x01\x02\x03\x04"
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    sock.sendall(bytes([0x81, 0x80 | len(payload)]) + mask + masked)


def test_origin_policy_accepts_loopback_and_rejects_foreign_origins():
    assert origin_allowed(None)
    assert origin_allowed("http://localhost:3000")
    assert origin_allowed("https://127.0.0.1:8000")
    assert origin_allowed("http://[::1]:5173")
    assert not origin_allowed("https://evil.example")
    assert not origin_allowed("null")
    assert not origin_allowed("file:///tmp/texthooker.html")
    assert not origin_allowed("http://[bad")
    assert origin_allowed("https://trusted.example", {"https://trusted.example"})


def test_websocket_server_rejects_cross_origin_and_bad_handshakes():
    got = []
    be = WebSocketHookBackend(mode="server", url="ws://127.0.0.1:0")
    assert be.attach("", on_text=got.append).attached
    try:
        port = be.bound_port
        with _raw_ws_request(port, origin="https://evil.example") as s:
            resp = s.recv(4096)
        assert resp.startswith(b"HTTP/1.1 403")

        for kwargs in (
            {"upgrade": False, "origin": "http://localhost:3000"},
            {"version": "12", "origin": "http://localhost:3000"},
            {"key": "not-a-valid-key", "origin": "http://localhost:3000"},
            {"origin": "null"},
            {"origin": "http://[bad"},
        ):
            with _raw_ws_request(port, **kwargs) as s:
                resp = s.recv(4096)
            assert resp.startswith(b"HTTP/1.1 4"), kwargs

        # A loopback browser origin is allowed and can send a text frame.
        with _raw_ws_request(port, origin="http://localhost:3000") as s:
            assert s.recv(4096).startswith(b"HTTP/1.1 101")
            _send_masked_text(s, "from browser")
            deadline = time.monotonic() + 2.0
            while not got and time.monotonic() < deadline:
                time.sleep(0.01)
        assert [ev.text for ev in got] == ["from browser"]
    finally:
        be.detach()


def test_websocket_server_origin_allowlist_env(monkeypatch):
    monkeypatch.setenv(
        "CRESCENT_WS_ALLOWED_ORIGINS",
        "https://trusted.example, chrome-extension://abcdef",
    )
    be = WebSocketHookBackend(mode="server", url="ws://127.0.0.1:0")
    assert be.attach("", on_text=lambda ev: None).attached
    try:
        port = be.bound_port
        with _raw_ws_request(port, origin="https://trusted.example") as s:
            assert s.recv(4096).startswith(b"HTTP/1.1 101")
        with _raw_ws_request(
                port, origin="chrome-extension://abcdef") as s:
            assert s.recv(4096).startswith(b"HTTP/1.1 101")
        with _raw_ws_request(port, origin="https://evil.example") as s:
            assert s.recv(4096).startswith(b"HTTP/1.1 403")
    finally:
        be.detach()


def test_websocket_server_remote_bind_requires_opt_in(monkeypatch):
    monkeypatch.delenv("CRESCENT_WS_ALLOW_REMOTE", raising=False)
    be = WebSocketHookBackend(mode="server", url="ws://0.0.0.0:0")
    with pytest.raises(ValueError, match="non-loopback"):
        be.attach("", on_text=lambda ev: None)
    assert not be.status.attached

    monkeypatch.setenv("CRESCENT_WS_ALLOW_REMOTE", "1")
    try:
        st = be.attach("", on_text=lambda ev: None)
        assert st.attached
    finally:
        be.detach()


def test_select_backend_passive_and_config_input_mode():
    from crescent.config import AppConfig, Profile

    cfg = AppConfig(input_mode="clipboard", hook_ws_mode="server", hook_ws_url="ws://127.0.0.1:6678")
    p = Profile(name="vn")
    assert cfg.input_mode_for(p) == "clipboard"

    ws_be = HookManager.select_backend("", backend_name="websocket", cfg=cfg)
    assert isinstance(ws_be, WebSocketHookBackend)
    assert ws_be.mode == "server"
    assert ws_be.url == "ws://127.0.0.1:6678"

    cb_be = HookManager.select_backend("", backend_name="clipboard", cfg=cfg)
    assert isinstance(cb_be, ClipboardWatchBackend)
