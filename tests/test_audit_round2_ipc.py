"""TDD regression tests for BUG-011: single-instance IPC liveness/ownership."""
from __future__ import annotations

import os
import socket
import stat


class _StubController:
    def __init__(self):
        self.activated = 0

    def requestActivate(self):
        self.activated += 1


def _identity(path):
    st = os.lstat(path)
    return st.st_dev, st.st_ino


def test_second_server_refuses_live_unresponsive_listener(tmp_path):
    sock_path = tmp_path / "live.sock"
    raw = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    raw.bind(str(sock_path))
    raw.listen(8)
    before = _identity(sock_path)
    from crescent.ipc import IpcServer

    srv = IpcServer(_StubController(), path=sock_path)
    try:
        assert srv.start() is False
        assert srv.existing_instance is True
        assert os.path.lexists(sock_path)
        st = os.lstat(sock_path)
        assert stat.S_ISSOCK(st.st_mode)
        assert _identity(sock_path) == before
    finally:
        srv.close()
        raw.close()


def test_stale_socket_file_is_reclaimed(tmp_path):
    from crescent.ipc import IpcServer

    sock_path = tmp_path / "stale.sock"
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(str(sock_path))
    stale.close()
    assert sock_path.exists()

    srv = IpcServer(_StubController(), path=sock_path)
    try:
        assert srv.start() is True
        assert srv.existing_instance is False
        st = os.lstat(sock_path)
        assert stat.S_ISSOCK(st.st_mode)
        assert stat.S_IMODE(st.st_mode) == 0o600
    finally:
        srv.close()
    assert not os.path.lexists(sock_path)


def test_close_leaves_replacement_socket_untouched(tmp_path):
    from crescent.ipc import IpcServer

    sock_path = tmp_path / "owned.sock"
    first = IpcServer(_StubController(), path=sock_path)
    assert first.start() is True
    replacement = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock_path.unlink()
        replacement.bind(str(sock_path))
        replacement.listen(1)
        replacement_id = _identity(sock_path)
        first.close()
        assert os.path.lexists(sock_path)
        assert stat.S_ISSOCK(os.lstat(sock_path).st_mode)
        assert _identity(sock_path) == replacement_id
    finally:
        first.close()
        replacement.close()
        sock_path.unlink(missing_ok=True)


def test_close_leaves_replacement_regular_file_untouched(tmp_path):
    from crescent.ipc import IpcServer

    sock_path = tmp_path / "owned-file.sock"
    first = IpcServer(_StubController(), path=sock_path)
    assert first.start() is True
    try:
        sock_path.unlink()
        sock_path.write_text("replacement", encoding="utf-8")
        first.close()
        assert sock_path.read_text(encoding="utf-8") == "replacement"
    finally:
        first.close()
        sock_path.unlink(missing_ok=True)


def test_failed_start_cleans_up_identity_and_own_path(monkeypatch, tmp_path):
    import crescent.ipc as ipc_mod

    sock_path = tmp_path / "fail-start.sock"
    real_chmod = os.chmod

    def fail_chmod(path, mode):
        raise PermissionError("denied")

    monkeypatch.setattr(ipc_mod.os, "chmod", fail_chmod)
    srv = ipc_mod.IpcServer(_StubController(), path=sock_path)
    assert srv.start() is False
    assert not os.path.lexists(sock_path)
    assert srv._bound_identity is None
    monkeypatch.setattr(ipc_mod.os, "chmod", real_chmod)
    sock_path.write_text("other", encoding="utf-8")
    srv.close()
    assert sock_path.read_text(encoding="utf-8") == "other"


def test_activate_existing_instance_retries_until_delivered(monkeypatch):
    import crescent.ui.app as app_mod
    from crescent import ipc

    calls = []

    def fake_send(cmd, **kwargs):
        calls.append((cmd, kwargs))
        if len(calls) < 3:
            return False, ""
        return True, "activated"

    monkeypatch.setattr(ipc, "send_command", fake_send)
    now = [0.0]

    def clock():
        return now[0]

    def sleep(dt):
        now[0] += dt

    assert app_mod._activate_existing_instance(
        grace_seconds=2.0,
        attempt_timeout=0.2,
        retry_interval=0.1,
        clock=clock,
        sleep=sleep,
    ) is True
    assert [cmd for cmd, _ in calls] == ["activate", "activate", "activate"]
    assert all(kwargs.get("timeout", 0) > 0 for _, kwargs in calls)
    assert now[0] > 0


def test_activate_existing_instance_is_bounded(monkeypatch):
    import crescent.ui.app as app_mod
    from crescent import ipc

    calls = []

    def fake_send(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return False, ""

    monkeypatch.setattr(ipc, "send_command", fake_send)
    now = [0.0]
    sleeps = []

    def clock():
        return now[0]

    def sleep(dt):
        sleeps.append(dt)
        now[0] += dt

    assert app_mod._activate_existing_instance(
        grace_seconds=0.5,
        attempt_timeout=0.2,
        retry_interval=0.1,
        clock=clock,
        sleep=sleep,
    ) is False
    assert len(calls) >= 2
    assert len(sleeps) >= 1
    assert now[0] <= 0.5 + 1e-9


def test_start_ipc_for_gui_hands_off_to_live_peer(monkeypatch):
    import crescent.ui.app as app_mod
    from crescent import ipc

    instances = []

    class _LivePeerServer:
        def __init__(self, controller, path=None):
            self.controller = controller
            self.path = path
            self.existing_instance = True
            self.peer_detail = "live"
            self.closed = False
            instances.append(self)

        def start(self):
            return False

        def close(self):
            self.closed = True

    monkeypatch.setattr(ipc, "IpcServer", _LivePeerServer)
    retries = []
    monkeypatch.setattr(
        app_mod, "_activate_existing_instance",
        lambda *args, **kwargs: retries.append(True) or True)
    fallback_calls = []
    monkeypatch.setattr(
        ipc, "send_command",
        lambda cmd, **kwargs: fallback_calls.append(cmd) or (True, "activated"))

    server, should_exit = app_mod._start_ipc_for_gui(object(), object())
    assert server is None
    assert should_exit is True
    assert retries == [True]
    assert fallback_calls == []
    assert len(instances) == 1 and instances[0].closed is True


def test_start_ipc_for_gui_non_live_failure_keeps_fallback(monkeypatch):
    import crescent.ui.app as app_mod
    from crescent import ipc

    instances = []

    class _FailedServer:
        def __init__(self, controller, path=None):
            self.controller = controller
            self.path = path
            self.existing_instance = False
            self.peer_detail = "foreign"
            self.closed = False
            instances.append(self)

        def start(self):
            return False

        def close(self):
            self.closed = True

    monkeypatch.setattr(ipc, "IpcServer", _FailedServer)
    retries = []
    monkeypatch.setattr(
        app_mod, "_activate_existing_instance",
        lambda *args, **kwargs: retries.append(True) or True)
    calls = []

    def fake_send(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return True, "activated"

    monkeypatch.setattr(ipc, "send_command", fake_send)

    server, should_exit = app_mod._start_ipc_for_gui(object(), object())
    assert server is None
    assert should_exit is True
    assert retries == []
    assert [cmd for cmd, _ in calls] == ["activate"]
    assert calls[0][1].get("timeout") == 0.5
    assert len(instances) == 1 and instances[0].closed is True
