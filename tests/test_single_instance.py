"""Single-instance activation and IPC activate command tests."""
from __future__ import annotations

import json
import socket
import threading

from crescent.ipc import IpcServer, send_command


class _StubController:
    def __init__(self):
        self.activated = 0

    def requestActivate(self) -> None:
        self.activated += 1


def test_ipc_dispatch_activate_calls_controller(tmp_path):
    stub = _StubController()
    srv = IpcServer(stub, path=tmp_path / "activate.sock")
    ok, detail = srv._dispatch("activate")
    assert ok is True
    assert detail == "activated"
    assert stub.activated == 1


def test_ipc_dispatch_activate_unavailable(tmp_path):
    class _NoActivate:
        pass

    srv = IpcServer(_NoActivate(), path=tmp_path / "noactivate.sock")
    ok, detail = srv._dispatch("activate")
    assert ok is False
    assert "unavailable" in detail


def test_send_command_activate_roundtrip(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    sock_path = tmp_path / "raw.sock"
    replies: list[dict] = []
    ready = threading.Event()

    def server():
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as srv:
            srv.bind(str(sock_path))
            srv.listen(1)
            ready.set()
            conn, _ = srv.accept()
            with conn:
                raw = conn.recv(4096).decode("utf-8")
                replies.append(json.loads(raw.splitlines()[0]))
                conn.sendall(b'{"ok": true, "detail": "activated"}\n')

    th = threading.Thread(target=server, daemon=True)
    th.start()
    assert ready.wait(2)
    # Use an isolated runtime dir matching the listener path.
    monkeypatch.setattr("crescent.ipc.socket_path", lambda: sock_path)
    ok, detail = send_command("activate")
    th.join(timeout=2)
    assert ok is True and detail == "activated"
    assert replies == [{"cmd": "activate"}]


def test_second_launch_exits_when_instance_already_running(monkeypatch):
    import crescent.ui.app as app_mod
    from crescent import ipc

    calls: list[tuple] = []

    def fake_send(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return True, "activated"

    monkeypatch.setattr(ipc, "send_command", fake_send)
    # Early handoff must return before importing/creating Qt objects.
    assert app_mod.run_app() == 0
    assert calls and calls[0][0] == "activate"
