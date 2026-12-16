"""TDD regression tests for audit round 2 follow-up fixes (config/ipc/app)."""
from __future__ import annotations

import fcntl
import json
import os
import socket
import stat
import threading
import time
from types import SimpleNamespace

import pytest


@pytest.fixture
def cfg_root(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    return tmp_path / "crescent"


class _StubController:
    def requestActivate(self):
        pass


# ── Finding 5: boolean values must not coerce as profile numbers ───────────

@pytest.mark.parametrize("payload", [
    {"interval_ms": True, "overlay_font_pt": False,
     "overlay_plate_opacity": True},
    {"interval_ms": False, "overlay_font_pt": True,
     "overlay_plate_opacity": False},
])
def test_profile_bool_numeric_fields_are_rejected(cfg_root, payload):
    from crescent.config import Profile

    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    data = {"name": "bools", **payload}
    (profiles / "bools.json").write_text(json.dumps(data), encoding="utf-8")

    loaded = Profile.load("bools")
    direct = Profile.from_dict(data)
    for profile in (loaded, direct):
        assert profile.interval_ms == 0
        assert profile.overlay_font_pt is None
        assert profile.overlay_plate_opacity is None


def test_profile_valid_numeric_strings_still_parse(cfg_root):
    from crescent.config import Profile

    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    data = {
        "name": "nums",
        "interval_ms": "450",
        "overlay_font_pt": "18",
        "overlay_plate_opacity": "0.75",
        "created_at": "123.5",
    }
    (profiles / "nums.json").write_text(json.dumps(data), encoding="utf-8")

    loaded = Profile.load("nums")
    direct = Profile.from_dict(data)
    for profile in (loaded, direct):
        assert profile.interval_ms == 450
        assert profile.overlay_font_pt == 18
        assert profile.overlay_plate_opacity == 0.75
        assert profile.created_at == 123.5


# ── Finding 6: legacy path-safe profile stems remain addressable ──────────

def test_legacy_dotdot_profile_is_listed_and_loaded_without_default_reset(cfg_root):
    from crescent.config import Profile

    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    (profiles / "default.json").write_text(
        json.dumps({"name": "default", "src_lang": "English"}),
        encoding="utf-8",
    )
    (profiles / "a..b.json").write_text(
        json.dumps({"name": "a..b", "src_lang": "French", "interval_ms": 321}),
        encoding="utf-8",
    )

    names = Profile.list_names()
    assert "a..b" in names
    assert "default" in names

    loaded = Profile.load("a..b")
    assert loaded.name == "a..b"
    assert loaded.src_lang == "French"
    assert loaded.interval_ms == 321
    # Loading a legacy profile must not overwrite or alias the default file.
    assert json.loads((profiles / "default.json").read_text(encoding="utf-8"))[
        "src_lang"
    ] == "English"


def test_legacy_overlong_stem_is_listed_and_loaded(cfg_root):
    from crescent.config import Profile

    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    legacy_name = "x" * 70
    (profiles / f"{legacy_name}.json").write_text(
        json.dumps({"name": legacy_name, "src_lang": "Japanese"}),
        encoding="utf-8",
    )

    assert legacy_name in Profile.list_names()
    loaded = Profile.load(legacy_name)
    assert loaded.name == legacy_name
    assert loaded.src_lang == "Japanese"


def test_legacy_profile_with_surrounding_whitespace_stem_roundtrips(cfg_root):
    from crescent.config import Profile

    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    legacy_name = " old..game "
    (profiles / f"{legacy_name}.json").write_text(
        json.dumps({"name": legacy_name, "src_lang": "Korean"}),
        encoding="utf-8",
    )

    assert legacy_name in Profile.list_names()
    loaded = Profile.load(legacy_name)
    assert loaded.name == legacy_name
    assert loaded.src_lang == "Korean"
    assert loaded.path().name == f"{legacy_name}.json"


def test_legacy_profile_traversal_still_blocked(cfg_root):
    from crescent.config import Profile

    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    (cfg_root / "escape.json").write_text(
        json.dumps({"name": "leaked", "src_lang": "Leaked"}),
        encoding="utf-8",
    )

    for bad in ("../escape", "a/b", "a\\b", "bad\x00name", ".", "..", ""):
        loaded = Profile.load(bad)
        assert loaded.src_lang != "Leaked"
        assert loaded.name == "default"


def test_legacy_profile_list_excludes_symlink_escape(cfg_root):
    from crescent.config import Profile

    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    outside = cfg_root / "outside.json"
    outside.write_text(
        json.dumps({"name": "evil..sym", "src_lang": "Outside"}),
        encoding="utf-8",
    )
    (profiles / "evil..sym.json").symlink_to(outside)

    assert "evil..sym" not in Profile.list_names()
    assert Profile.load("evil..sym").src_lang != "Outside"


def test_new_invalid_profile_names_still_refused_on_save(cfg_root):
    from crescent.config import Profile

    profiles = cfg_root / "profiles"
    profiles.mkdir(parents=True)
    for bad in ("a..b", "../escape", "bad/name", "x" * 65, ""):
        with pytest.raises(ValueError):
            Profile(name=bad).save()
    assert not (profiles / "a..b.json").exists()


# ── Finding 7: UTF-8 filename byte budget (Linux NAME_MAX safety) ──────────

def test_profile_name_utf8_byte_limit_and_boundary(cfg_root):
    from crescent.config import (
        PROFILE_NAME_MAX_BYTES,
        Profile,
        profile_name_is_valid,
        profiles_dir,
    )

    assert PROFILE_NAME_MAX_BYTES > 0
    assert profile_name_is_valid("x" * 64)

    emoji64 = "\U0001F600" * 64
    assert len(emoji64.encode("utf-8")) > PROFILE_NAME_MAX_BYTES
    assert not profile_name_is_valid(emoji64)
    with pytest.raises(ValueError):
        Profile(name=emoji64).save()

    # Exactly at the UTF-8 byte boundary is accepted and saves cleanly.
    boundary = "\U0001F600" * (PROFILE_NAME_MAX_BYTES // 4)
    assert len(boundary) <= 64
    assert len(boundary.encode("utf-8")) == PROFILE_NAME_MAX_BYTES
    assert profile_name_is_valid(boundary)
    Profile(name=boundary, src_lang="Japanese").save()
    assert (profiles_dir() / f"{boundary}.json").is_file()
    assert Profile.load(boundary).src_lang == "Japanese"

    over = boundary + "a"
    assert len(over.encode("utf-8")) > PROFILE_NAME_MAX_BYTES
    assert not profile_name_is_valid(over)
    with pytest.raises(ValueError):
        Profile(name=over).save()


# ── Finding 8: IPC start/close serialized with sibling lock file ───────────

def _lock_path(sock_path):
    return sock_path.with_name(sock_path.name + ".lock")


def test_ipc_start_waits_for_lock_and_sees_peer_that_bound_before_listen(tmp_path):
    from crescent.ipc import IpcServer

    sock_path = tmp_path / "race.sock"
    lock_path = _lock_path(sock_path)
    holder_bound = threading.Event()
    allow_listen = threading.Event()
    release_holder = threading.Event()
    holder_errors: list[str] = []

    def holder():
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        raw = None
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            raw = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            raw.bind(str(sock_path))  # bound, deliberately not listening yet
            holder_bound.set()
            if not allow_listen.wait(2.0):
                holder_errors.append("listen wait timed out")
                return
            raw.listen(8)
            fcntl.flock(fd, fcntl.LOCK_UN)
            release_holder.wait(2.0)
        except Exception as exc:  # pragma: no cover - diagnostic path
            holder_errors.append(repr(exc))
            holder_bound.set()
        finally:
            if raw is not None:
                raw.close()
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(fd)

    holder_thread = threading.Thread(target=holder, daemon=True)
    holder_thread.start()
    assert holder_bound.wait(2.0)
    assert not holder_errors

    result: dict = {}

    def contender():
        srv = IpcServer(_StubController(), path=sock_path)
        try:
            result["started"] = srv.start()
            result["existing"] = srv.existing_instance
            result["path_present"] = sock_path.exists()
        finally:
            srv.close()

    contender_thread = threading.Thread(target=contender, daemon=True)
    contender_thread.start()
    time.sleep(0.15)
    # The second starter must wait for the first process's lifecycle lock
    # instead of classifying the bind-only socket as stale and replacing it.
    assert contender_thread.is_alive()

    allow_listen.set()
    contender_thread.join(timeout=3.0)
    assert not contender_thread.is_alive()
    assert result.get("started") is False
    assert result.get("existing") is True
    assert result.get("path_present") is True

    release_holder.set()
    holder_thread.join(timeout=2.0)
    assert not holder_thread.is_alive()
    assert not holder_errors

    lock_mode = stat.S_IMODE(os.lstat(lock_path).st_mode)
    assert lock_mode == 0o600


def test_ipc_lock_file_symlink_is_rejected_without_touching_target(tmp_path):
    from crescent.ipc import IpcServer

    sock_path = tmp_path / "symlink.sock"
    target = tmp_path / "victim.txt"
    target.write_text("do-not-touch", encoding="utf-8")
    _lock_path(sock_path).symlink_to(target)

    srv = IpcServer(_StubController(), path=sock_path)
    try:
        assert srv.start() is False
        assert not sock_path.exists()
        assert target.read_text(encoding="utf-8") == "do-not-touch"
    finally:
        srv.close()


def test_concurrent_ipc_starts_do_not_double_bind(tmp_path):
    from crescent.ipc import IpcServer

    sock_path = tmp_path / "concurrent.sock"
    n = 2
    barrier = threading.Barrier(n)
    results: list[tuple[IpcServer, bool]] = []
    results_lock = threading.Lock()
    errors: list[str] = []

    def worker():
        srv = IpcServer(_StubController(), path=sock_path)
        try:
            barrier.wait(timeout=2.0)
            started = srv.start()
            with results_lock:
                results.append((srv, started))
        except Exception as exc:  # pragma: no cover - diagnostic path
            with results_lock:
                errors.append(repr(exc))

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=4.0)
    try:
        assert all(not t.is_alive() for t in threads)
        assert not errors
        assert len(results) == n
        winners = [(srv, started) for srv, started in results if started]
        losers = [(srv, started) for srv, started in results if not started]
        assert len(winners) == 1
        assert len(losers) == 1
        assert losers[0][0].existing_instance is True
        st = os.lstat(sock_path)
        assert stat.S_ISSOCK(st.st_mode)
        assert stat.S_IMODE(st.st_mode) == 0o600
    finally:
        for srv, _started in results:
            srv.close()


def test_ipc_close_leaves_replacement_path_under_lock(tmp_path):
    from crescent.ipc import IpcServer

    sock_path = tmp_path / "close-race.sock"
    first = IpcServer(_StubController(), path=sock_path)
    assert first.start() is True
    replacement = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock_path.unlink()
        replacement.bind(str(sock_path))
        replacement.listen(1)
        st_before = os.lstat(sock_path)
        first.close()
        st_after = os.lstat(sock_path)
        assert (st_before.st_dev, st_before.st_ino) == (
            st_after.st_dev, st_after.st_ino)
    finally:
        first.close()
        replacement.close()
        sock_path.unlink(missing_ok=True)


# ── Finding 10: app startup activation fallback/reclaim ────────────────────

def test_start_ipc_for_gui_reclaims_when_live_peer_dies_during_activation(
        monkeypatch):
    import crescent.ui.app as app_mod
    from crescent import ipc

    instances: list = []

    class _Server:
        def __init__(self, controller, path=None):
            self.index = len(instances)
            self.controller = controller
            self.path = path
            self.existing_instance = self.index == 0
            self.peer_detail = "live" if self.index == 0 else ""
            self.closed = False
            instances.append(self)

        def start(self):
            return self.index != 0

        def close(self):
            self.closed = True

    monkeypatch.setattr(ipc, "IpcServer", _Server)
    monkeypatch.setattr(
        app_mod, "_activate_existing_instance", lambda *a, **k: False)
    fallback_calls: list = []
    monkeypatch.setattr(
        ipc, "send_command",
        lambda cmd, **kw: fallback_calls.append((cmd, kw)) or (False, ""),
    )
    connected: list = []
    app = SimpleNamespace(
        aboutToQuit=SimpleNamespace(connect=connected.append))

    server, should_exit = app_mod._start_ipc_for_gui(object(), app)
    assert len(instances) == 2
    assert instances[0].closed is True
    assert server is instances[1]
    assert should_exit is False
    assert app._crescent_ipc is server
    assert connected == [server.close]
    assert fallback_calls == []


def test_start_ipc_for_gui_live_peer_activation_failure_is_explicit_failure(
        monkeypatch, capsys):
    import crescent.ui.app as app_mod
    from crescent import ipc

    instances: list = []

    class _Server:
        def __init__(self, controller, path=None):
            self.existing_instance = True
            self.peer_detail = "live"
            self.closed = False
            instances.append(self)

        def start(self):
            return False

        def close(self):
            self.closed = True

    monkeypatch.setattr(ipc, "IpcServer", _Server)
    monkeypatch.setattr(
        app_mod, "_activate_existing_instance", lambda *a, **k: False)
    fallback_calls: list = []
    monkeypatch.setattr(
        ipc, "send_command",
        lambda cmd, **kw: fallback_calls.append((cmd, kw)) or (True, "activated"),
    )

    server, should_exit = app_mod._start_ipc_for_gui(object(), object())
    assert server is None
    assert should_exit is not True
    assert isinstance(should_exit, int) and not isinstance(should_exit, bool)
    assert should_exit != 0
    assert len(instances) == 2
    assert all(s.closed for s in instances)
    assert fallback_calls == []
    assert capsys.readouterr().err.strip()


def test_start_ipc_for_gui_normal_handoff_still_exits_success(monkeypatch):
    import crescent.ui.app as app_mod
    from crescent import ipc

    instances: list = []

    class _LivePeer:
        def __init__(self, controller, path=None):
            self.existing_instance = True
            self.peer_detail = "live"
            self.closed = False
            instances.append(self)

        def start(self):
            return False

        def close(self):
            self.closed = True

    monkeypatch.setattr(ipc, "IpcServer", _LivePeer)
    monkeypatch.setattr(
        app_mod, "_activate_existing_instance", lambda *a, **k: True)
    fallback_calls: list = []
    monkeypatch.setattr(
        ipc, "send_command",
        lambda cmd, **kw: fallback_calls.append((cmd, kw)) or (True, "activated"),
    )

    server, should_exit = app_mod._start_ipc_for_gui(object(), object())
    assert server is None
    assert should_exit is True
    assert len(instances) == 1 and instances[0].closed is True
    assert fallback_calls == []


# ── IPC trigger/ocr-once accept extra-region-only capture targets ──────────

class _CaptureController:
    def __init__(self, *, region_valid, capture_available=None):
        self.regionValid = region_valid
        if capture_available is not None:
            self.captureRegionAvailable = capture_available
        self.calls: list[str] = []

    def triggerCapture(self):
        self.calls.append("trigger")

    def ocrOnce(self):
        self.calls.append("ocr-once")


def test_ipc_trigger_and_ocr_once_accept_extra_region_when_main_region_invalid(tmp_path):
    from crescent.ipc import IpcServer

    ctrl = _CaptureController(region_valid=False, capture_available=True)
    srv = IpcServer(ctrl, path=tmp_path / "ipc.sock")
    assert srv._dispatch("trigger") == (True, "triggered")
    assert srv._dispatch("ocr-once") == (True, "ocr-once")
    assert ctrl.calls == ["trigger", "ocr-once"]


def test_ipc_trigger_and_ocr_once_reject_when_no_capture_region_available(tmp_path):
    from crescent.ipc import IpcServer

    ctrl = _CaptureController(region_valid=False, capture_available=False)
    srv = IpcServer(ctrl, path=tmp_path / "ipc.sock")
    assert srv._dispatch("trigger") == (False, "no region set")
    assert srv._dispatch("ocr-once") == (False, "no region set")
    assert ctrl.calls == []

    # Stubs without captureRegionAvailable still fall back to regionValid.
    stub = _CaptureController(region_valid=False)
    stub_srv = IpcServer(stub, path=tmp_path / "ipc2.sock")
    assert stub_srv._dispatch("trigger") == (False, "no region set")
    assert stub_srv._dispatch("ocr-once") == (False, "no region set")
    assert stub.calls == []
