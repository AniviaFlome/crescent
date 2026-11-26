import json
import time

from crescent.hook.cdp_backend import _WsClient
from crescent.hook.manager import HookManager
from crescent.hook.passive import ClipboardWatchBackend, WebSocketHookBackend


def test_clipboard_watch_detects_changes_and_guards_self_copy():
    state = {"text": "initial"}
    got = []
    be = ClipboardWatchBackend(poll_ms=100, reader_fn=lambda: state["text"])
    st = be.attach("clipboard", got.append)
    assert st.attached is True
    try:
        # Self-copied text must be ignored (no feedback loop)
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
