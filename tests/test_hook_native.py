import base64
import hashlib
import json
import os
import socket
import struct
import threading
import time

from crescent.hook.cdp_backend import CdpBackend
from crescent.hook.frida_backend import FridaBackend
from crescent.hook.manager import HookManager
from crescent.hook.native_agents import build_native_agent
from crescent.hook.proc_backend import search_text_in_memory

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def test_native_agent_contains_all_engines_and_rpc():
    src = build_native_agent("auto", include_freetype=True)
    for token in (
        "il2cpp_string_new",
        "mono_string_new",
        "pango_layout_set_text",
        "hb_buffer_add_utf8",
        "TTF_RenderUTF8_Blended",
        "FT_Load_Char",
        "this.returnAddress",
        "insertHook",
        "searchText",
    ):
        assert token in src, token


def test_frida_auto_caller_split_hcode_and_search():
    inserted = []

    class FakeExports:
        def insert_hook(self, spec):
            inserted.append(spec)
            return True

        def remove_hook(self, key):
            return True

        def search_text(self, query, cap):
            return [{"addr": "0x7f1234", "encoding": "utf-8", "hook_code": "R@0x7f1234", "preview": query}]

    class FakeScript:
        def __init__(self):
            self.handler = None
            self.exports_sync = FakeExports()

        def on(self, kind, fn):
            self.handler = fn

        def load(self):
            pass

        def unload(self):
            pass

        def emit(self, text, ctx, fn="il2cpp_string_new"):
            self.handler(
                {"type": "send", "payload": {"type": "text", "text": text, "from": fn, "ctx": ctx, "addr": "0x1000"}},
                None,
            )

    class FakeSession:
        def __init__(self, script):
            self._s = script

        def create_script(self, src):
            assert "pango_layout_set_text" in src
            return self._s

        def detach(self):
            pass

    class FakeFrida:
        def __init__(self):
            self.script = FakeScript()

        def attach(self, target):
            return FakeSession(self.script)

    ff = FakeFrida()
    be = FridaBackend(kind="auto", frida_mod=ff)
    mgr = HookManager(backend=be, flush_ms=0)
    mgr.start(1234)
    try:
        ff.script.emit("最初の会話です", "0x55550001")
        ff.script.emit("メニュー項目名", "0x55550002")
        assert len(mgr.threads()) == 2
        assert mgr.insert_hook_code("HV@libpango-1.0.so!pango_layout_set_text") is True
        assert inserted and inserted[0]["module"] == "libpango-1.0.so"
        hits = mgr.search_hooks("最初の会話です")
        assert hits and hits[0]["addr"] == "0x7f1234"
    finally:
        mgr.stop()


def _send_ws_server_text(conn: socket.socket, text: str) -> None:
    data = text.encode("utf-8")
    n = len(data)
    if n < 126:
        hdr = bytes([0x81, n])
    else:
        hdr = bytes([0x81, 126]) + struct.pack("!H", n)
    conn.sendall(hdr + data)


def test_cdp_backend_local_websocket_roundtrip():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(4)

    stop = threading.Event()

    def serve():
        srv.settimeout(0.5)
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            try:
                req = conn.recv(4096).decode("latin1")
                if req.startswith("GET /json "):
                    body = json.dumps([{
                        "type": "page",
                        "title": "RPG Maker MZ Game",
                        "webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/devtools/page/1",
                    }]).encode("utf-8")
                    resp = (
                        "HTTP/1.1 200 OK\r\n"
                        "Content-Type: application/json\r\n"
                        f"Content-Length: {len(body)}\r\n\r\n"
                    ).encode("ascii") + body
                    conn.sendall(resp)
                    conn.close()
                elif "Upgrade: websocket" in req:
                    key = ""
                    for ln in req.splitlines():
                        if ln.lower().startswith("sec-websocket-key:"):
                            key = ln.split(":", 1)[1].strip()
                    accept = base64.b64encode(
                        hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()
                    ).decode("ascii")
                    conn.sendall((
                        "HTTP/1.1 101 Switching Protocols\r\n"
                        "Upgrade: websocket\r\n"
                        "Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                    ).encode("ascii"))
                    # Push one RPG Maker dialogue binding event
                    binding = {
                        "method": "Runtime.bindingCalled",
                        "params": {
                            "name": "__crescentHook",
                            "payload": json.dumps({
                                "thread": "RPGMaker:Game_Message",
                                "text": "勇者は剣を手に取った！",
                            }),
                        },
                    }
                    _send_ws_server_text(conn, json.dumps(binding))
                    time.sleep(0.3)
                    conn.close()
            except Exception:
                try:
                    conn.close()
                except OSError:
                    pass

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    got = []
    be = CdpBackend(port=port)
    try:
        st = be.attach(port, got.append)
        assert st.attached is True
        for _ in range(50):
            if got:
                break
            time.sleep(0.02)
        assert len(got) == 1
        assert got[0].text == "勇者は剣を手に取った！"
        assert got[0].thread_name == "RPGMaker:Game_Message"
    finally:
        be.detach()
        stop.set()
        srv.close()
        t.join(timeout=1.0)


def test_procmem_search_text_in_memory():
    # Allocate a unique marker in our own process memory
    marker = "CRESCENT_UNIQUE_MEM_TOKEN_987654321"
    _keep_alive = marker.encode("utf-8")
    hits = search_text_in_memory(os.getpid(), marker, max_regions=200, max_hits=5)
    assert isinstance(hits, list)
    assert len(hits) >= 1
    assert hits[0]["hook_code"].startswith("R@0x")
    assert _keep_alive  # keep buffer alive until after scan
