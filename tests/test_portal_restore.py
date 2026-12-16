"""Persisted ScreenCast restore tokens: storage, portal flow, controller hooks."""
import json
import os
import sys
from types import ModuleType
from types import SimpleNamespace as NS

import pytest

from crescent.capture.portal import PortalCapture, PortalError
from crescent.config import PortalRestoreTokenStore


class Variant:
    def __init__(self, signature, value):
        self.value = value

    def unpack(self):
        def unpack(value):
            if isinstance(value, Variant):
                return unpack(value.value)
            if isinstance(value, dict):
                return {k: unpack(v) for k, v in value.items()}
            if isinstance(value, tuple):
                return tuple(unpack(v) for v in value)
            return value
        return unpack(self.value)


@pytest.fixture
def gi(monkeypatch):
    timers = {}
    pending = []

    class Loop:
        runs = 0

        def run(self):
            Loop.runs += 1
            if pending:
                pending.pop(0)()
            elif timers:
                _, callback = timers.popitem()
                callback()

        def quit(self):
            pass

    def timeout_add(ms, callback):
        timers[1] = callback
        return 1

    gst = NS(init=lambda _: None, State=NS(NULL=0, PLAYING=1, PAUSED=2),
             StateChangeReturn=NS(FAILURE=-1), MessageType=NS(ERROR=1, EOS=2),
             MapFlags=NS(READ=1))
    video = NS(VideoInfo=NS(new_from_caps=lambda caps: caps),
               buffer_get_video_meta=lambda buf: buf.meta)
    gio = NS(DBusSignalFlags=NS(NONE=0), DBusCallFlags=NS(NONE=0),
             BusType=NS(SESSION=0))
    glib = NS(Variant=Variant, MainLoop=Loop, timeout_add=timeout_add,
              source_remove=lambda ident: timers.pop(ident),
              VariantType=NS(new=lambda s: s))
    module = ModuleType("gi")
    module.require_version = lambda *args: None
    repository = ModuleType("gi.repository")
    repository.Gst, repository.GstVideo = gst, video
    repository.Gio, repository.GLib = gio, glib
    monkeypatch.setitem(sys.modules, "gi", module)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    return NS(Gst=gst, GstVideo=video, Gio=gio, GLib=glib, timers=timers,
              pending=pending, Loop=Loop)


def test_store_roundtrip_permissions_and_scoping(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store = PortalRestoreTokenStore()
    store.set("default", "window", "token-a", title="Game", name="game",
              identity="window|title=Game")
    store.set("default", "monitor", "token-b")
    store.set("game", "window", "token-c")
    path = store.path
    assert path.exists()
    assert path.stat().st_mode & 0o777 == 0o600
    assert store.get("default", "window") == "token-a"
    assert store.get("default", "monitor") == "token-b"
    assert store.get("game", "window") == "token-c"
    assert store.get("game", "monitor") is None
    assert store.get("missing", "window") is None
    entry = store.entry("default", "window")
    assert entry["token"] == "token-a"
    assert entry["title"] == "Game" and entry["name"] == "game"
    assert "token-a" not in repr(store)

    store.clear("default", "window")
    assert store.get("default", "window") is None
    assert store.get("default", "monitor") == "token-b"
    assert store.get("game", "window") == "token-c"
    assert store.path.stat().st_mode & 0o777 == 0o600

    store.clear_profile("default")
    assert store.get("default", "monitor") is None
    assert store.get("game", "window") == "token-c"
    store.clear()
    assert store.get("game", "window") is None


def test_store_ignores_corrupt_or_malformed_files_and_tightens_mode(
        tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store = PortalRestoreTokenStore()
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text("{not json", encoding="utf-8")
    assert store.get("default", "window") is None
    store.set("default", "window", "fresh")
    assert store.get("default", "window") == "fresh"
    assert store.path.stat().st_mode & 0o777 == 0o600
    store.path.write_text(json.dumps({
        "profiles": {"default": {"window": {"token": 123}},
                     "bad": []}}), encoding="utf-8")
    os.chmod(store.path, 0o644)
    assert store.get("default", "window") is None
    store.set("default", "monitor", "fixed")
    assert store.path.stat().st_mode & 0o777 == 0o600
    assert store.get("default", "monitor") == "fixed"


def _install_selection_fakes(cap, gi, monkeypatch, request):
    bus = NS(get_unique_name=lambda: ":1.42")
    gi.Gio.bus_get_sync = lambda *args: bus
    closed, fds, started = [], [], []

    def open_fd(*args):
        fd = os.open(os.devnull, os.O_RDONLY)
        fds.append(fd)
        return fd

    def start(*args):
        started.append(args)

    monkeypatch.setattr(cap, "_request", request)
    monkeypatch.setattr(cap, "_open_pipewire_remote", open_fd)
    monkeypatch.setattr(cap, "_start_pipeline", start)
    monkeypatch.setattr(cap, "_close_remote", lambda *args: closed.append(args))
    return closed, fds, started


def _standard_request(requests, *, restore_token=None, title="Game",
                      name="Display", source_type=2):
    def request(bus, method, params, **kwargs):
        requests.append((method, params.unpack()))
        if method == "CreateSession":
            return {"session_handle": "/session/test"}
        if method == "Start":
            result = {"streams": [(17, {"size": (640, 480),
                                        "position": (-640, 10),
                                        "source_type": source_type,
                                        "title": title, "name": name})]}
            if restore_token is not None:
                result["restore_token"] = restore_token
            return result
        return {}
    return request


def test_select_requests_persist_mode_and_saved_token(
        gi, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store = PortalRestoreTokenStore()
    store.set("default", "window", "saved-token")
    cap = PortalCapture()
    requests = []
    _install_selection_fakes(
        cap, gi, monkeypatch,
        _standard_request(requests, restore_token="new-token"))
    stream = cap.select(want_window=True)
    assert stream.title == "Game"
    select_calls = [p for m, p in requests if m == "SelectSources"]
    assert len(select_calls) == 1
    options = select_calls[0][1]
    assert options["types"] == 2
    assert options["persist_mode"] == 2
    assert options["restore_token"] == "saved-token"
    assert store.get("default", "window") == "new-token"
    entry = store.entry("default", "window")
    assert entry["title"] == "Game" and entry["name"] == "Display"
    assert entry["source_type"] == "window"
    assert "title=Game" in entry["identity"]
    assert store.path.stat().st_mode & 0o777 == 0o600
    cap.close()


def test_first_selection_has_no_restore_token_but_saves_returned_token(
        gi, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store = PortalRestoreTokenStore()
    cap = PortalCapture()
    requests = []
    _install_selection_fakes(
        cap, gi, monkeypatch,
        _standard_request(requests, restore_token="initial-token",
                          source_type=1))
    cap.select(want_window=False)
    options = next(p for m, p in requests if m == "SelectSources")[1]
    assert options["types"] == 1
    assert options["persist_mode"] == 2
    assert "restore_token" not in options
    assert store.get("default", "monitor") == "initial-token"
    assert store.get("default", "window") is None
    cap.close()


def test_select_token_scoped_by_profile_and_source(gi, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store = PortalRestoreTokenStore()
    store.set("default", "window", "default-window")
    store.set("default", "monitor", "default-monitor")
    store.set("game", "window", "game-window")

    recorded = []

    def request(bus, method, params, **kwargs):
        recorded.append((method, params.unpack()))
        if method == "CreateSession":
            return {"session_handle": "/session/test"}
        if method == "Start":
            return {"streams": [(17, {"size": (100, 50),
                                      "position": (0, 0),
                                      "source_type": 1 if any(
                                          m == "SelectSources"
                                          and p[1].get("types") == 1
                                          for m, p in recorded)
                                      else 2,
                                      "title": "Src", "name": "src"})]}
        return {}

    cap = PortalCapture(restore_store=store)
    _install_selection_fakes(cap, gi, monkeypatch, request)
    cap.select(want_window=True, profile="game")
    opts = [p for m, p in recorded if m == "SelectSources"][-1][1]
    assert opts["restore_token"] == "game-window"
    cap.close()

    recorded.clear()
    cap.select(want_window=False, profile="default")
    opts = [p for m, p in recorded if m == "SelectSources"][-1][1]
    assert opts["restore_token"] == "default-monitor"
    cap.close()


@pytest.mark.parametrize("fail_method", ["SelectSources", "Start"])
def test_invalid_restore_token_falls_back_to_fresh_picker_once(
        gi, monkeypatch, tmp_path, fail_method):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store = PortalRestoreTokenStore()
    store.set("default", "window", "stale-token")
    cap = PortalCapture()
    calls, sessions, closed = [], [], []
    state = {"has_token": False}

    def request(bus, method, params, **kwargs):
        calls.append((method, params.unpack()))
        if method == "CreateSession":
            path = f"/session/{len(sessions) + 1}"
            sessions.append(path)
            return {"session_handle": path}
        if method == "SelectSources":
            options = params.unpack()[1]
            state["has_token"] = options.get("restore_token") == "stale-token"
            if state["has_token"] and fail_method == "SelectSources":
                raise PortalError("portal SelectSources cancelled (response=2)")
            return {}
        if method == "Start":
            if state["has_token"] and fail_method == "Start":
                raise PortalError("portal Start cancelled (response=2)")
            return {"streams": [(17, {"size": (640, 480), "position": (0, 0),
                                      "source_type": 2, "title": "Game",
                                      "name": "Display"})],
                    "restore_token": "fresh-token"}
        return {}

    bus = NS(get_unique_name=lambda: ":1.42")
    gi.Gio.bus_get_sync = lambda *args: bus
    fds = []

    def open_fd(*args):
        fd = os.open(os.devnull, os.O_RDONLY)
        fds.append(fd)
        return fd

    monkeypatch.setattr(cap, "_request", request)
    monkeypatch.setattr(cap, "_open_pipewire_remote", open_fd)
    monkeypatch.setattr(cap, "_start_pipeline", lambda *args: None)
    monkeypatch.setattr(cap, "_close_remote", lambda *args: closed.append(args))
    stream = cap.select(want_window=True)
    assert stream.title == "Game"
    select_calls = [p for m, p in calls if m == "SelectSources"]
    assert len(select_calls) == 2
    first_opts = select_calls[0][1]
    second_opts = select_calls[1][1]
    assert first_opts["restore_token"] == "stale-token"
    assert first_opts["persist_mode"] == 2
    assert "restore_token" not in second_opts
    assert second_opts["persist_mode"] == 2
    assert len(sessions) == 2
    assert closed == [((bus, "/session/1", "Session"))]
    assert store.get("default", "window") == "fresh-token"
    cap.close()
    assert closed[-1][1:] == ("/session/2", "Session")
    for fd in fds:
        with pytest.raises(OSError):
            os.fstat(fd)


def test_restore_fallback_is_bounded_and_clears_stale_token(
        gi, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store = PortalRestoreTokenStore()
    store.set("default", "window", "stale-token")
    cap = PortalCapture()
    calls, sessions, closed = [], [], []

    def request(bus, method, params, **kwargs):
        calls.append((method, params.unpack()))
        if method == "CreateSession":
            path = f"/session/{len(sessions) + 1}"
            sessions.append(path)
            return {"session_handle": path}
        if method == "SelectSources":
            options = params.unpack()[1]
            if options.get("restore_token"):
                raise PortalError("portal SelectSources cancelled (response=2)")
            raise PortalError("portal SelectSources cancelled (response=1)")
        return {}

    bus = NS(get_unique_name=lambda: ":1.42")
    gi.Gio.bus_get_sync = lambda *args: bus
    monkeypatch.setattr(cap, "_request", request)
    monkeypatch.setattr(cap, "_open_pipewire_remote",
                        lambda *args: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(cap, "_start_pipeline", lambda *args: None)
    monkeypatch.setattr(cap, "_close_remote", lambda *args: closed.append(args))
    with pytest.raises(PortalError) as excinfo:
        cap.select(want_window=True)
    assert "stale-token" not in str(excinfo.value)
    assert len([1 for m, _ in calls if m == "SelectSources"]) == 2
    assert len(sessions) == 2
    assert [c[1] for c in closed] == ["/session/1", "/session/2"]
    assert all(c[2] == "Session" for c in closed)
    assert store.get("default", "window") is None
    assert cap.stream is None


class _Stream:
    def __init__(self, source_type="window", title="Game", name="game",
                 position=None):
        self.source_type = source_type
        self.title = title
        self.name = name
        self.position = position
        self.fd = -1


class _FakePortal:
    def __init__(self, stream=None, next_stream=None, on_select=None):
        self.stream = stream
        self.next_stream = next_stream
        self.on_select = on_select
        self.closed = 0
        self.profiles = []

    def frame(self):
        return None

    def set_restore_profile(self, profile):
        self.profiles.append(profile)

    def select(self, want_window=True):
        self.stream = self.next_stream or _Stream(
            "window" if want_window else "monitor")
        self.next_stream = None
        if self.on_select is not None:
            self.on_select(self.stream)
        return self.stream

    def close(self):
        self.closed += 1
        self.stream = None


def _controller(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController
    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    return ctrl


def test_controller_clears_tokens_on_unpin_for_current_profile(
        qapp, tmp_path, monkeypatch):
    store = PortalRestoreTokenStore()
    ctrl = _controller(tmp_path, monkeypatch)
    try:
        store.set("default", "window", "w")
        store.set("default", "monitor", "m")
        store.set("game", "window", "g")
        ctrl.portal = _FakePortal(_Stream())
        ctrl.clearPortalSource()
        assert store.get("default", "window") is None
        assert store.get("default", "monitor") is None
        assert store.get("game", "window") == "g"
    finally:
        ctrl.shutdown()


def test_controller_clears_old_source_token_when_source_changes(
        qapp, tmp_path, monkeypatch):
    store = PortalRestoreTokenStore()
    ctrl = _controller(tmp_path, monkeypatch)
    try:
        store.set("default", "monitor", "old-monitor")
        store.set("default", "window", "old-window")

        def persist(stream):
            store.set("default", stream.source_type,
                      "new-" + stream.source_type)

        ctrl.portal = _FakePortal(
            _Stream("monitor", title="Display"),
            next_stream=_Stream("window", title="Game", name="game"),
            on_select=persist)
        ctrl.selectPortalWindow()
        assert store.get("default", "monitor") is None
        assert store.get("default", "window") == "new-window"
        ctrl.portal.next_stream = _Stream(
            "monitor", title="Display", position=(0, 0))
        ctrl.selectPortalMonitor()
        assert store.get("default", "window") is None
        assert store.get("default", "monitor") == "new-monitor"
    finally:
        ctrl.shutdown()


def test_controller_scopes_portal_selection_to_active_profile(
        qapp, tmp_path, monkeypatch):
    from crescent.config import Profile

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    store = PortalRestoreTokenStore()
    store.set("game", "window", "game-token")
    ctrl = _controller(tmp_path, monkeypatch)
    try:
        Profile(name="game").save()
        ctrl.switchProfile("game")
        portal = _FakePortal(_Stream())
        ctrl.portal = portal
        ctrl.selectPortalWindow()
        assert portal.profiles[-1] == "game"
        assert store.get("default", "window") is None
    finally:
        ctrl.shutdown()


def test_tokens_never_appear_in_diagnostics(qapp, tmp_path, monkeypatch):
    store = PortalRestoreTokenStore()
    ctrl = _controller(tmp_path, monkeypatch)
    try:
        token = "secret-restore-token-value"
        store.set("default", "window", token)
        assert token not in repr(store)
        assert token not in ctrl._build_report()
    finally:
        ctrl.shutdown()
