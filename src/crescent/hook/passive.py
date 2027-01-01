"""Zero-injection passive text sources: Clipboard Watch and WebSocket Receiver.

Stdlib-only:
- ClipboardWatchBackend: continuous clipboard monitoring
  with a self-copy loop guard so Crescent's own `copyText` / `clipboard_auto_output`
  never triggers an infinite re-translation loop.
- WebSocketHookBackend: RFC 6455 WebSocket client or server, compatible with textractor-websocket, 0xDC00/agent,
  and browser/engine plugins.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import selectors
import socket
import struct
import threading
import time
import urllib.parse

from ..net import is_loopback_host
from ..textio.clipboard import read_clipboard
from .base import HookBackend, HookEvent, HookStatus
from .cdp_backend import _WS_GUID, _WsClient


class ClipboardWatchBackend(HookBackend):
    """Continuous clipboard watcher with self-copy loop guard."""

    name = "clipboard"

    def __init__(
        self,
        *,
        poll_ms: int = 300,
        reader_fn=None,
        ignore_ttl_s: float = 4.0,
    ):
        self.poll_ms = max(100, min(2000, int(poll_ms)))
        self._reader = reader_fn or read_clipboard
        self._ignore_ttl_s = float(ignore_ttl_s)
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_text = None
        self._last_seen = ""
        self._ignored: list[tuple[str, float]] = []
        self._lock = threading.Lock()
        self._status = HookStatus(backend=self.name)

    def available(self) -> bool:
        return True

    def list_processes(self) -> list[dict]:
        return []

    def ignore_text(self, text: str) -> None:
        """Record text written by Crescent itself so the watcher skips it."""
        clean = (text or "").strip()
        if not clean:
            return
        now = time.monotonic()
        with self._lock:
            self._ignored = [(s, t) for s, t in self._ignored if now - t < self._ignore_ttl_s]
            self._ignored.append((clean, now))
            del self._ignored[:-16]

    def _is_ignored(self, text: str) -> bool:
        now = time.monotonic()
        with self._lock:
            self._ignored = [(s, t) for s, t in self._ignored if now - t < self._ignore_ttl_s]
            return any(s == text for s, _ in self._ignored)

    def attach(self, pid_or_name: int | str = "clipboard", on_text=None) -> HookStatus:
        self.detach()
        self._on_text = on_text
        self._stop_ev.clear()
        try:
            self._last_seen = (self._reader() or "").strip()
        except Exception:
            self._last_seen = ""
        self._thread = threading.Thread(
            target=self._poll_loop, name="crescent-clipboard-watch", daemon=True
        )
        self._thread.start()
        self._status = HookStatus(
            attached=True,
            process="Clipboard",
            pid=0,
            detail=f"watching ({self.poll_ms} ms)",
            backend=self.name,
            kind="passive",
        )
        return self._status

    def _poll_loop(self) -> None:
        interval = self.poll_ms / 1000.0
        while not self._stop_ev.wait(interval):
            try:
                cur = (self._reader() or "").strip()
            except Exception:
                continue
            if not cur or cur == self._last_seen:
                continue
            self._last_seen = cur
            if self._is_ignored(cur):
                continue
            ev = HookEvent(
                text=cur,
                address="clipboard",
                info="Clipboard",
                thread_id="clipboard",
                thread_name="Clipboard",
                hook_code="E:clipboard",
            )
            cb = self._on_text
            if cb is not None:
                try:
                    cb(ev)
                except Exception:
                    pass

    def detach(self) -> None:
        self._stop_ev.set()
        t = self._thread
        self._thread = None
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.0)
        self._status = HookStatus(backend=self.name)

    @property
    def status(self) -> HookStatus:
        return self._status


def _parse_ws_payload(raw: str) -> tuple[str, str]:
    """Extract from plain text or JSON WebSocket payload."""
    s = (raw or "").strip()
    if not s:
        return "WebSocket", ""
    if s.startswith("{") and s.endswith("}"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                text = str(
                    obj.get("sentence")
                    or obj.get("text")
                    or obj.get("content")
                    or obj.get("data")
                    or ""
                ).strip()
                thread = str(obj.get("thread") or obj.get("name") or obj.get("process") or "WebSocket").strip()
                return thread or "WebSocket", text
        except ValueError:
            pass
    return "WebSocket", s


_WS_MAX_HEADER_BYTES = 16 * 1024
_WS_MAX_FRAME_BYTES = 1024 * 1024
_WS_ALLOWED_ORIGINS_ENV = "CRESCENT_WS_ALLOWED_ORIGINS"
_WS_ALLOW_REMOTE_ENV = "CRESCENT_WS_ALLOW_REMOTE"


def _allowed_ws_origins() -> set[str]:
    raw = os.environ.get(_WS_ALLOWED_ORIGINS_ENV, "")
    return {
        part.strip().lower().rstrip("/")
        for part in raw.split(",")
        if part.strip()
    }


def origin_allowed(origin: str | None, allowed: set[str] | None = None) -> bool:
    """Check a WebSocket Origin header against loopback/allowlist policy.

    A missing Origin is accepted for non-browser clients. Browser origins
    must be loopback http(s) origins or listed in
    ``CRESCENT_WS_ALLOWED_ORIGINS`` (comma-separated).
    """
    raw = (origin or "").strip()
    if not raw:
        return True
    normalized = raw.lower().rstrip("/")
    if normalized in (allowed if allowed is not None else _allowed_ws_origins()):
        return True
    if normalized == "null":
        return False
    try:
        parsed = urllib.parse.urlparse(raw)
        host = parsed.hostname
    except Exception:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    return is_loopback_host(host or "")


def _validate_ws_handshake(hdr_raw: bytes) -> tuple[dict[str, str] | None, int, str]:
    """Validate an RFC 6455 opening handshake.

    Returns ``(headers, 0, "")`` on success or ``(None, status, reason)``.
    """
    try:
        text = hdr_raw.decode("latin1")
    except Exception:
        return None, 400, "Bad Request"
    lines = text.split("\r\n")
    parts = lines[0].split() if lines else []
    if (len(parts) != 3 or parts[0] != "GET"
            or not parts[1].startswith("/")
            or not parts[2].startswith("HTTP/1.1")):
        return None, 400, "Bad Request"
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if not line:
            continue
        if ":" not in line:
            return None, 400, "Bad Request"
        name, value = line.split(":", 1)
        key = name.strip().lower()
        if not key:
            return None, 400, "Bad Request"
        val = value.strip()
        if key in headers:
            if key in ("sec-websocket-key", "origin"):
                return None, 400, "Bad Request"
            headers[key] += ", " + val
        else:
            headers[key] = val

    def has_token(header: str, token: str) -> bool:
        return any(part.strip().lower() == token
                   for part in headers.get(header, "").split(","))

    if not has_token("upgrade", "websocket"):
        return None, 400, "Bad Request"
    if not has_token("connection", "upgrade"):
        return None, 400, "Bad Request"
    if headers.get("sec-websocket-version", "").strip() != "13":
        return None, 400, "Bad Request"
    ws_key = headers.get("sec-websocket-key", "").strip()
    try:
        raw_key = base64.b64decode(ws_key.encode("ascii"), validate=True)
    except Exception:
        return None, 400, "Bad Request"
    if len(raw_key) != 16:
        return None, 400, "Bad Request"
    if "origin" in headers and not origin_allowed(headers["origin"]):
        return None, 403, "Forbidden"
    return headers, 0, ""


def _decode_ws_frames(
    buf: bytearray,
    *,
    fragments: list[bytes] | None = None,
    pongs: list[bytes] | None = None,
) -> tuple[list[str], bool]:
    """Decode complete RFC 6455 frames from a server-side client buffer."""
    texts: list[str] = []
    closed = False
    frags = fragments if fragments is not None else []
    while len(buf) >= 2:
        b0, b1 = buf[0], buf[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        pos = 2
        if length == 126:
            if len(buf) < 4:
                break
            length = struct.unpack("!H", buf[2:4])[0]
            pos = 4
        elif length == 127:
            if len(buf) < 10:
                break
            length = struct.unpack("!Q", buf[2:10])[0]
            pos = 10
        if length > _WS_MAX_FRAME_BYTES:
            closed = True
            buf.clear()
            break
        need = pos + (4 if masked else 0) + length
        if len(buf) < need:
            break
        mask = bytes(buf[pos : pos + 4]) if masked else b""
        data_start = pos + (4 if masked else 0)
        data = bytes(buf[data_start : data_start + length])
        del buf[:need]
        if masked:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        if opcode == 0x8:
            closed = True
            break
        if opcode == 0x9:
            if pongs is not None:
                pongs.append(data[:125])
            continue
        if opcode == 0x1:
            frags.clear()
            if fin:
                texts.append(data.decode("utf-8", errors="replace"))
            else:
                frags.append(data)
        elif opcode == 0x0 and frags:
            if sum(len(f) for f in frags) + len(data) > _WS_MAX_FRAME_BYTES:
                closed = True
                frags.clear()
                break
            frags.append(data)
            if fin:
                texts.append(b"".join(frags).decode("utf-8", errors="replace"))
                frags.clear()
    return texts, closed


class WebSocketHookBackend(HookBackend):
    """RFC 6455 WebSocket texthooker backend."""

    name = "websocket"

    def __init__(self, *, mode: str = "client", url: str = "ws://127.0.0.1:6677"):
        self.mode = (mode or "client").strip().lower()
        if self.mode not in ("client", "server"):
            self.mode = "client"
        self.url = (url or "ws://127.0.0.1:6677").strip()
        self._stop_ev = threading.Event()
        self._thread: threading.Thread | None = None
        self._ws: _WsClient | None = None
        self._srv: socket.socket | None = None
        self._on_text = None
        self._bound_port = 0
        self._status = HookStatus(backend=self.name)

    def available(self) -> bool:
        return True

    def list_processes(self) -> list[dict]:
        return []

    @property
    def bound_port(self) -> int:
        return self._bound_port

    def attach(self, pid_or_name: int | str = "", on_text=None) -> HookStatus:
        self.detach()
        self._on_text = on_text
        self._stop_ev.clear()
        target_url = str(pid_or_name or "").strip()
        url = target_url if target_url.startswith("ws://") else self.url

        if self.mode == "server":
            parsed = urllib.parse.urlparse(url)
            host = parsed.hostname or "127.0.0.1"
            if (not is_loopback_host(host)
                    and os.environ.get(_WS_ALLOW_REMOTE_ENV) != "1"):
                raise ValueError(
                    f"refusing to bind WebSocket hook server to non-loopback "
                    f"host {host!r}; set {_WS_ALLOW_REMOTE_ENV}=1 to allow "
                    f"remote clients")
            port = 6677 if parsed.port is None else parsed.port
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                srv.bind((host, port))
                self._bound_port = srv.getsockname()[1]
                srv.listen(8)
                srv.setblocking(False)
            except Exception:
                try:
                    srv.close()
                except OSError:
                    pass
                raise
            self._srv = srv
            self._status = HookStatus(
                attached=True,
                process=f"ws://{host}:{self._bound_port}",
                pid=self._bound_port,
                detail=f"WebSocket server on {host}:{self._bound_port}",
                backend=self.name,
                kind="passive",
            )
            self._thread = threading.Thread(
                target=self._server_loop, name="crescent-ws-hook-server", daemon=True
            )
            self._thread.start()
            return self._status

        ws = _WsClient(url, timeout=4.0)
        self._ws = ws
        self._status = HookStatus(
            attached=True,
            process=url,
            pid=0,
            detail=f"WebSocket client ({url})",
            backend=self.name,
            kind="passive",
        )
        self._thread = threading.Thread(
            target=self._client_loop, name="crescent-ws-hook-client", daemon=True
        )
        self._thread.start()
        return self._status

    def _emit_raw(self, raw: str) -> None:
        thread, text = _parse_ws_payload(raw)
        if not text:
            return
        ev = HookEvent(
            text=text,
            address=self._status.process or self.url,
            info=thread,
            thread_name=thread,
            hook_code=f"E:ws:{thread}",
        )
        cb = self._on_text
        if cb is not None:
            try:
                cb(ev)
            except Exception:
                pass

    def _client_loop(self) -> None:
        ws = self._ws
        if ws is None:
            return
        while not self._stop_ev.is_set():
            try:
                msg = ws.recv_text()
            except EOFError:
                break
            except Exception:
                break
            if msg:
                self._emit_raw(msg)

    def _server_loop(self) -> None:
        srv = self._srv
        if srv is None:
            return
        sel = selectors.DefaultSelector()
        sel.register(srv, selectors.EVENT_READ, data="accept")
        clients: dict[socket.socket, dict] = {}
        try:
            while not self._stop_ev.is_set():
                for key, _ in sel.select(timeout=0.1):
                    if key.data == "accept":
                        try:
                            conn, _ = srv.accept()
                            conn.setblocking(False)
                            clients[conn] = {"upgraded": False, "buf": bytearray(), "frags": []}
                            sel.register(conn, selectors.EVENT_READ, data="client")
                        except OSError:
                            pass
                    else:
                        conn = key.fileobj
                        assert isinstance(conn, socket.socket)
                        st = clients.get(conn)
                        if st is None:
                            continue
                        try:
                            chunk = conn.recv(16384)
                        except OSError:
                            chunk = b""
                        if not chunk:
                            self._drop_client(sel, clients, conn)
                            continue
                        buf = st["buf"]
                        buf.extend(chunk)
                        if not st["upgraded"]:
                            if len(buf) > _WS_MAX_HEADER_BYTES and b"\r\n\r\n" not in buf:
                                self._drop_client(sel, clients, conn)
                                continue
                            if b"\r\n\r\n" not in buf:
                                continue
                            hdr_raw, rest = bytes(buf).split(b"\r\n\r\n", 1)
                            if len(hdr_raw) > _WS_MAX_HEADER_BYTES:
                                self._drop_client(sel, clients, conn)
                                continue
                            buf[:] = rest
                            headers, status, reason = _validate_ws_handshake(hdr_raw)
                            if headers is None:
                                try:
                                    conn.sendall((
                                        f"HTTP/1.1 {status} {reason}\r\n"
                                        "Connection: close\r\n"
                                        "Content-Length: 0\r\n\r\n"
                                    ).encode("ascii"))
                                except OSError:
                                    pass
                                self._drop_client(sel, clients, conn)
                                continue
                            ws_key = headers["sec-websocket-key"]
                            accept = base64.b64encode(
                                hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()
                            ).decode("ascii")
                            try:
                                conn.sendall((
                                    "HTTP/1.1 101 Switching Protocols\r\n"
                                    "Upgrade: websocket\r\n"
                                    "Connection: Upgrade\r\n"
                                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                                ).encode("ascii"))
                                st["upgraded"] = True
                            except OSError:
                                self._drop_client(sel, clients, conn)
                                continue
                        if st["upgraded"]:
                            if len(buf) > _WS_MAX_FRAME_BYTES + 16:
                                self._drop_client(sel, clients, conn)
                                continue
                            pongs: list[bytes] = []
                            texts, closed = _decode_ws_frames(
                                buf, fragments=st["frags"], pongs=pongs
                            )
                            for payload in pongs:
                                try:
                                    conn.sendall(bytes([0x8A, len(payload)]) + payload)
                                except OSError:
                                    closed = True
                            for t in texts:
                                self._emit_raw(t)
                            if closed:
                                self._drop_client(sel, clients, conn)
        finally:
            for conn in list(clients):
                self._drop_client(sel, clients, conn)
            try:
                sel.close()
            except Exception:
                pass

    @staticmethod
    def _drop_client(sel, clients: dict, conn: socket.socket) -> None:
        try:
            sel.unregister(conn)
        except Exception:
            pass
        clients.pop(conn, None)
        try:
            conn.close()
        except OSError:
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
        srv = self._srv
        self._srv = None
        t = self._thread
        self._thread = None
        if t is not None and t is not threading.current_thread():
            t.join(timeout=1.0)
        if ws is not None:
            ws.close()
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
        self._bound_port = 0
        self._status = HookStatus(backend=self.name)

    @property
    def status(self) -> HookStatus:
        return self._status
