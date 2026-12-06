"""Chrome DevTools Protocol (CDP) hook backend for RPG Maker MV/MZ / NW.js / Electron.

Stdlib-only (urllib + minimal RFC 6455 WebSocket client). Connects to a game
launched with `--remote-debugging-port=<port>` (default 9222), registers a
Runtime binding, and hooks RPG Maker `Window_Message.prototype.add` /
`Game_Message.prototype.add`, TyranoScript, and a DOM fallback.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import socket
import struct
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from .base import HookBackend, HookEvent, HookStatus

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

_CDP_INJECT_JS = """
(() => {
  if (window.__crescentCdpInstalled) return 'already';
  window.__crescentCdpInstalled = true;
  const emit = (thread, text) => {
    try {
      const s = String(text || '').trim();
      if (s && typeof window.__crescentHook === 'function') {
        window.__crescentHook(JSON.stringify({thread, text: s}));
      }
    } catch (e) {}
  };
  let hooked = [];
  if (typeof Game_Message !== 'undefined' && Game_Message.prototype && Game_Message.prototype.add) {
    const orig = Game_Message.prototype.add;
    Game_Message.prototype.add = function(text) {
      emit('RPGMaker:Game_Message', text);
      return orig.apply(this, arguments);
    };
    hooked.push('Game_Message');
  }
  if (typeof Window_Message !== 'undefined' && Window_Message.prototype && Window_Message.prototype.startMessage) {
    const origStart = Window_Message.prototype.startMessage;
    Window_Message.prototype.startMessage = function() {
      try {
        if (typeof $gameMessage !== 'undefined' && $gameMessage.allText) {
          emit('RPGMaker:Window_Message', $gameMessage.allText());
        }
      } catch (e) {}
      return origStart.apply(this, arguments);
    };
    hooked.push('Window_Message');
  }
  if (!hooked.length && typeof MutationObserver !== 'undefined' && document && document.body) {
    let lastDom = '';
    const obs = new MutationObserver(() => {
      const el = document.querySelector('.message_inner, .textbox, #message, [data-dialogue]') || document.body;
      const t = (el && el.innerText ? el.innerText : '').trim();
      if (t && t !== lastDom && t.length <= 600) {
        lastDom = t;
        emit('DOM', t);
      }
    });
    obs.observe(document.body, {childList: true, subtree: true, characterData: true});
    hooked.push('DOM');
  }
  return hooked.join(',');
})();
"""


class _WsClient:
    """Minimal RFC 6455 client for local CDP WebSocket endpoints."""

    def __init__(self, url: str, timeout: float = 5.0):
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        self._sock = socket.create_connection((host, port), timeout=timeout)
        try:
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            req = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            )
            self._sock.sendall(req.encode("ascii"))
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = self._sock.recv(4096)
                if not chunk:
                    raise RuntimeError("CDP WebSocket handshake closed")
                resp += chunk
            header_raw, self._buf = resp.split(b"\r\n\r\n", 1)
            header_text = header_raw.decode("latin1")
            lines = header_text.splitlines()
            if not lines or " 101 " not in lines[0]:
                raise RuntimeError(f"CDP WebSocket rejected: {lines[0] if lines else 'empty'}")
            expected = base64.b64encode(
                hashlib.sha1((key + _WS_GUID).encode("ascii")).digest()
            ).decode("ascii")
            if expected not in header_text:
                raise RuntimeError("CDP WebSocket accept key mismatch")
            self._sock.settimeout(0.5)
        except Exception:
            try:
                self._sock.close()
            except OSError:
                pass
            raise

    def send_text(self, text: str) -> None:
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        n = len(payload)
        header = bytearray([0x81])
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    _MAX_FRAME_BYTES = 16 * 1024 * 1024

    def _recv_exact(
        self, n: int, *, wait_after_first: bool = False, stop_ev: threading.Event | None = None
    ) -> bytes:
        while len(self._buf) < n:
            if stop_ev is not None and stop_ev.is_set():
                raise EOFError("WebSocket stopped")
            try:
                chunk = self._sock.recv(4096)
            except TimeoutError:
                if wait_after_first and (stop_ev is None or not stop_ev.is_set()):
                    continue
                raise
            if not chunk:
                raise EOFError("WebSocket closed")
            self._buf += chunk
        out = self._buf[:n]
        self._buf = self._buf[n:]
        return out

    def _send_pong(self, payload: bytes) -> None:
        p = payload[:125]
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(p))
        self._sock.sendall(bytes([0x8A, 0x80 | len(p)]) + mask + masked)

    def recv_text(self, stop_ev: threading.Event | None = None) -> str | None:
        fragments: list[bytes] = []
        total = 0
        while True:
            try:
                hdr = self._recv_exact(2, wait_after_first=bool(fragments), stop_ev=stop_ev)
            except TimeoutError:
                return None
            fin = bool(hdr[0] & 0x80)
            opcode = hdr[0] & 0x0F
            masked = bool(hdr[1] & 0x80)
            length = hdr[1] & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2, wait_after_first=True, stop_ev=stop_ev))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8, wait_after_first=True, stop_ev=stop_ev))[0]
            if length > self._MAX_FRAME_BYTES or total + length > self._MAX_FRAME_BYTES:
                raise EOFError("WebSocket frame too large")
            mask = self._recv_exact(4, wait_after_first=True, stop_ev=stop_ev) if masked else b""
            data = self._recv_exact(length, wait_after_first=True, stop_ev=stop_ev)
            if masked:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x8:  # close
                raise EOFError("WebSocket close frame")
            if opcode == 0x9:  # ping -> pong (echo payload per RFC 6455 §5.5.3)
                self._send_pong(data)
                if not fragments:
                    return None
                continue
            if opcode == 0x1 or (opcode == 0x0 and fragments):
                fragments.append(data)
                total += len(data)
                if fin:
                    return b"".join(fragments).decode("utf-8", errors="replace")
                continue
            return None

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass


def _port_from_pid(pid: int, proc_root: Path = Path("/proc")) -> int | None:
    try:
        raw = (proc_root / str(pid) / "cmdline").read_bytes().decode("utf-8", "replace")
    except OSError:
        return None
    m = re.search(r"--remote-debugging-port=(\d+)", raw)
    return int(m.group(1)) if m else None


class CdpBackend(HookBackend):
    name = "cdp"

    def __init__(self, port: int = 9222, proc_root: Path = Path("/proc")):
        self.port = int(port)
        self._proc_root = proc_root
        self._ws: _WsClient | None = None
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_text = None
        self._status = HookStatus(backend=self.name)
        self._msg_id = 0

    def available(self) -> bool:
        return True

    def list_processes(self) -> list[dict]:
        from .wine_env import list_processes
        return [
            p.to_dict()
            for p in list_processes(proc_root=self._proc_root)
            if p.engine_hint == "rpgmaker" or "--remote-debugging-port" in p.cmdline
        ]

    def _resolve_port(self, target: int | str) -> int:
        if isinstance(target, int):
            p = _port_from_pid(target, self._proc_root)
            if p is not None:
                return p
            if 1024 <= target <= 65535:
                return target
            return self.port
        s = str(target or "").strip()
        if s.startswith("http"):
            parsed = urllib.parse.urlparse(s)
            return parsed.port or self.port
        if s.isdigit():
            val = int(s)
            p = _port_from_pid(val, self._proc_root)
            if p is not None:
                return p
            if 1024 <= val <= 65535:
                return val
            return self.port
        return self.port

    def attach(self, pid_or_name: int | str = 9222, on_text=None) -> HookStatus:
        self.detach()
        port = self._resolve_port(pid_or_name)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3.0) as resp:
                targets = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            raise RuntimeError(
                f"CDP endpoint 127.0.0.1:{port} unreachable ({e}). "
                "Launch the NW.js / RPG Maker game with `crescent --launch-hook` "
                f"or `--remote-debugging-port={port}`."
            ) from e
        ws_url = ""
        title = ""
        for t in targets or []:
            if isinstance(t, dict) and t.get("webSocketDebuggerUrl") and (t.get("type") == "page" or not ws_url):
                ws_url = str(t["webSocketDebuggerUrl"])
                title = str(t.get("title") or t.get("url") or "CDP page")
                if t.get("type") == "page":
                    break
        if not ws_url:
            raise RuntimeError(f"No inspectable CDP page found on 127.0.0.1:{port}")

        ws = _WsClient(ws_url, timeout=4.0)
        self._ws = ws
        self._on_text = on_text
        self._stop_ev.clear()
        try:
            self._send_cdp("Runtime.enable", {})
            self._send_cdp("Runtime.addBinding", {"name": "__crescentHook"})
            self._send_cdp("Runtime.evaluate", {"expression": _CDP_INJECT_JS})
        except Exception:
            self._ws = None
            ws.close()
            raise

        self._status = HookStatus(
            attached=True,
            process=title,
            pid=port,
            detail=f"CDP 127.0.0.1:{port}",
            backend=self.name,
            kind="native",
        )
        self._thread = threading.Thread(target=self._read_loop, name="crescent-cdp-hook", daemon=True)
        self._thread.start()
        return self._status

    def _send_cdp(self, method: str, params: dict) -> None:
        if self._ws is None:
            return
        self._msg_id += 1
        self._ws.send_text(json.dumps({"id": self._msg_id, "method": method, "params": params}))

    def _read_loop(self) -> None:
        ws = self._ws
        if ws is None:
            return
        while not self._stop_ev.is_set():
            try:
                raw = ws.recv_text(stop_ev=self._stop_ev)
            except EOFError:
                break
            except Exception:
                break
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get("method") != "Runtime.bindingCalled":
                continue
            params = msg.get("params") or {}
            if params.get("name") != "__crescentHook":
                continue
            try:
                inner = json.loads(params.get("payload") or "{}")
            except ValueError:
                continue
            text = str(inner.get("text") or "").strip()
            if not text:
                continue
            thread = str(inner.get("thread") or "CDP")
            ev = HookEvent(
                text=text,
                address=f"cdp:{self._status.pid}",
                info=thread,
                thread_name=thread,
                hook_code=f"E:cdp:{thread}",
                pid=self._status.pid,
            )
            cb = self._on_text
            if cb is not None:
                try:
                    cb(ev)
                except Exception:
                    pass

    def detach(self) -> None:
        self._stop_ev.set()
        ws = self._ws
        self._ws = None
        if ws is not None:
            try:
                ws._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        t = self._thread
        self._thread = None
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.0)
        if ws is not None:
            ws.close()
        self._status = HookStatus(backend=self.name)

    @property
    def status(self) -> HookStatus:
        return self._status
