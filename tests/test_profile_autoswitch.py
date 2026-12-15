"""Profile auto-switch matching, opt-out, guards and watcher lifecycle."""
from __future__ import annotations

import pytest

from crescent.autoswitch import match_profiles, normalize_game_exe
from crescent.hook.base import ProcessInfo


def _proc(pid: int, name: str, *, exe_path: str = "", cmdline: str = "",
          kind: str = "proton64") -> ProcessInfo:
    return ProcessInfo(
        pid=pid, name=name, cmdline=cmdline or name,
        kind=kind, exe_path=exe_path)


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", "")
    monkeypatch.delenv("FLATPAK_ID", raising=False)
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


def _setup_profiles(ctrl, mapping: dict[str, str]) -> None:
    from crescent.config import Profile

    ctrl.profile.save()
    for name, exe in mapping.items():
        Profile(name=name, game_exe=exe).save()
    ctrl.cfg.profile_order = ["default", *mapping.keys()]
    ctrl.cfg.save()


def test_match_profiles_basename_case_path_and_pid_safety():
    assert normalize_game_exe("1234") == ""
    assert normalize_game_exe(r"C:\Games\MyGame.exe") == "mygame.exe"
    numeric = match_profiles(
        [("numeric", "4321")],
        [_proc(4321, "4321", cmdline="4321")],
    )
    assert numeric == []

    procs = [
        _proc(10, "MyGame.exe", exe_path=r"C:\Games\MyGame.exe"),
        _proc(11, "other.exe", cmdline=r"C:\Games\other.exe"),
    ]
    matches = match_profiles(
        [("path-profile", r"C:\Games\MyGame.exe"),
         ("case-profile", "MYGAME.EXE")],
        procs,
    )
    assert [m.profile for m in matches] == ["path-profile", "case-profile"]
    assert matches[0].process_pids == (10,)
    assert matches[0].process_names == ("mygame.exe",)

    # Exact basename match only: no substring/PID confusion.
    assert match_profiles([("short", "game.exe")], procs) == []
    assert [m.profile for m in match_profiles(
        [("stem", "mygame")], procs)] == ["stem"]
    assert match_profiles([("nothing", "")], procs) == []


def test_controller_auto_switches_on_matching_game_exe(controller):
    _setup_profiles(controller, {"game": r"C:\Games\MyGame.exe"})
    toasts: list[str] = []
    controller.toastRequested.connect(toasts.append)
    procs = [_proc(77, "MyGame.exe", exe_path=r"C:\Games\MyGame.exe")]

    assert controller._apply_profile_autoswitch(procs) == "game"
    assert controller.activeProfile == "game"
    assert any("Auto-switched profile: game" in t for t in toasts)

    from crescent.config import AppConfig

    assert AppConfig.load().active_profile == "game"


def test_auto_switch_does_not_repeat_or_thrash_while_process_stays(controller):
    _setup_profiles(controller, {"game": "MyGame.exe"})
    procs = [_proc(100, "MyGame.exe")]

    assert controller._apply_profile_autoswitch(procs) == "game"
    assert controller._apply_profile_autoswitch(procs) is None

    # Manual override while the same game process is still running is respected.
    controller.switchProfile("default")
    assert controller.activeProfile == "default"
    assert controller._apply_profile_autoswitch(procs) is None
    assert controller.activeProfile == "default"

    # After the process exits, a later matching launch can auto-switch again.
    assert controller._apply_profile_autoswitch([]) is None
    assert controller._apply_profile_autoswitch([_proc(101, "MyGame.exe")]) == "game"
    assert controller.activeProfile == "game"


def test_auto_switch_defers_to_dirty_profile_editor(controller):
    _setup_profiles(controller, {"game": "MyGame.exe"})
    procs = [_proc(200, "MyGame.exe")]

    controller.profileEditor.setValue("src_lang", "Japanese")
    assert controller.profileEditor.dirty
    assert controller._apply_profile_autoswitch(procs) is None
    assert controller.activeProfile == "default"

    controller.discardProfile()
    assert not controller.profileEditor.dirty
    assert controller._apply_profile_autoswitch(procs) == "game"
    assert controller.activeProfile == "game"


def test_profile_auto_switch_opt_out_persists_and_stops(controller):
    _setup_profiles(controller, {"game": "MyGame.exe"})
    procs = [_proc(300, "MyGame.exe")]
    assert controller.profileAutoSwitch is True
    assert controller._profile_watch_timer.isActive() is False  # headless: no timer

    controller.setProfileAutoSwitch(False)
    assert controller.profileAutoSwitch is False
    from crescent.config import AppConfig

    assert AppConfig.load().profile_auto_switch is False
    assert controller._apply_profile_autoswitch(procs) is None
    assert controller.activeProfile == "default"
    assert not controller._profile_watch_timer.isActive()

    controller.setProfileAutoSwitch(True)
    assert controller.profileAutoSwitch is True
    assert AppConfig.load().profile_auto_switch is True
    assert controller._apply_profile_autoswitch(procs) == "game"


def test_settings_editor_and_config_roundtrip_profile_auto_switch(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    from crescent.config import AppConfig
    from crescent.ui.editors import SettingsEditor

    cfg = AppConfig()
    assert cfg.profile_auto_switch is True
    assert AppConfig.load().profile_auto_switch is True
    editor = SettingsEditor(cfg)
    assert editor.values["profile_auto_switch"] is True
    editor.setValue("profile_auto_switch", False)
    assert editor.dirty
    assert editor.values["profile_auto_switch"] is False
    editor.save()
    assert AppConfig.load().profile_auto_switch is False
    assert AppConfig.from_dict({"profile_auto_switch": False}).profile_auto_switch is False
    assert AppConfig.from_dict({"profile_auto_switch": "yes"}).profile_auto_switch is True


def test_background_scan_switches_profile(controller, monkeypatch):
    from PySide6.QtTest import QTest

    from crescent.hook import wine_env

    _setup_profiles(controller, {"game": "MyGame.exe"})
    procs = [_proc(401, "MyGame.exe")]
    monkeypatch.setattr(wine_env, "list_processes", lambda *a, **k: procs)
    controller.headless = False
    try:
        controller._trigger_profile_autoswitch()
        for _ in range(100):
            if not controller._profile_autoswitch_busy and controller.activeProfile == "game":
                break
            QTest.qWait(10)
        assert controller._profile_autoswitch_busy is False
        assert controller.activeProfile == "game"
    finally:
        controller.headless = True


def test_background_scan_unavailable_process_list_is_graceful(controller, monkeypatch):
    from PySide6.QtTest import QTest

    from crescent.hook import wine_env

    def _boom(*a, **k):
        raise RuntimeError("proc unavailable")

    monkeypatch.setattr(wine_env, "list_processes", _boom)
    controller.headless = False
    try:
        controller._trigger_profile_autoswitch()
        for _ in range(100):
            if not controller._profile_autoswitch_busy:
                break
            QTest.qWait(10)
        assert controller._profile_autoswitch_busy is False
        assert controller.activeProfile == "default"
        # Direct delivery of a missing/None snapshot must never crash either.
        controller._on_profile_autoswitch_result(
            controller._profile_autoswitch_seq, None)
        assert controller.activeProfile == "default"
    finally:
        controller.headless = True


def test_headless_controller_starts_no_watch_timer_and_shutdown_stops_it(controller):
    assert controller._profile_watch_timer.isActive() is False
    assert controller._profile_watch_timer.interval() == 2000
    assert controller.headless is True
    assert controller._apply_profile_autoswitch([]) is None

    controller._profile_watch_timer.start()
    assert controller._profile_watch_timer.isActive()
    seq = controller._profile_autoswitch_seq
    controller.shutdown()
    assert controller._profile_watch_timer.isActive() is False
    assert controller._profile_autoswitch_seq == seq + 1
