"""TDD regression tests for audit round 2 state fixes (BUG-009/005/012/013)."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("PySide6.QtCore")

from PySide6.QtCore import QObject, Signal

from crescent.ui.engine_stdio import PROTOCOL_VERSION, EngineStdio


def _req(kind, **fields):
    body = {"v": PROTOCOL_VERSION, "type": kind}
    body.update(fields)
    return json.dumps(body)


class EngineStub(QObject):
    """Small controller surface for pure engine protocol checks."""

    translationReady = Signal()
    errorRaised = Signal(str, str)
    stateChanged = Signal()

    def __init__(self, *, busy_on_trigger=True, settling_on_trigger=False,
                 region_valid=True, region_stale=False, switch_mode="accept",
                 parent=None):
        super().__init__(parent)
        self.running = False
        self.busy = False
        self.stage = "idle"
        self.activeProfile = "default"
        self.regionValid = region_valid
        self.regionStale = region_stale
        self.regionText = ""
        self.lastSrc = ""
        self.lastDst = ""
        self.lastProvider = ""
        self.lastLatencyMs = 0
        self.lastConfidence = 0.0
        self.lastSrcLang = ""
        self.ocrEngine = ""
        self._busy_on_trigger = busy_on_trigger
        self._settling_on_trigger = settling_on_trigger
        self._switch_mode = switch_mode
        self._triggers = 0
        self._switch_calls = []

    def triggerCapture(self):
        self._triggers += 1
        if self._busy_on_trigger:
            self.busy = True
            self.stage = "capture"
            self.stateChanged.emit()
        elif self._settling_on_trigger:
            self.stage = "settling"
            self.stateChanged.emit()

    def switchProfile(self, name):
        self._switch_calls.append(name)
        if self._switch_mode == "accept":
            self.activeProfile = str(name)
            return None
        if self._switch_mode == "false":
            self.activeProfile = str(name)
            return False
        return None

    def shutdown(self):
        pass


def _engine(controller):
    eng = EngineStdio(controller, wire_io=False)
    eng.emitted = []
    eng._emit = lambda msg: eng.emitted.append(msg)
    return eng


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


# ── BUG-009: canonical profile-name validation / safe overwrite ─────────────

def test_bug009_create_invalid_name_never_overwrites_default(controller):
    from crescent.config import profiles_dir

    default_path = profiles_dir() / "default.json"
    controller.profile.src_lang = "French"
    controller.profile.save()
    before_default = default_path.read_text(encoding="utf-8")
    before_names = list(controller.profiles.names)
    toasts = []
    controller.toastRequested.connect(toasts.append)

    controller.createProfile("a..b")

    assert default_path.read_text(encoding="utf-8") == before_default
    assert list(controller.profiles.names) == before_names
    assert controller.activeProfile == "default"
    assert not (profiles_dir() / "a..b.json").exists()
    assert toasts and "invalid" in toasts[-1].lower()


def test_bug009_rename_invalid_name_keeps_both_profiles_intact(controller):
    from crescent.config import profiles_dir

    controller.createProfile("game")
    default_path = profiles_dir() / "default.json"
    game_path = profiles_dir() / "game.json"
    before_default = default_path.read_text(encoding="utf-8")
    before_game = game_path.read_text(encoding="utf-8")
    toasts = []
    controller.toastRequested.connect(toasts.append)

    controller.renameProfile("game", "a..b")

    assert default_path.read_text(encoding="utf-8") == before_default
    assert game_path.read_text(encoding="utf-8") == before_game
    assert not (profiles_dir() / "a..b.json").exists()
    assert controller.activeProfile == "game"
    assert toasts and "invalid" in toasts[-1].lower()


def test_bug009_profile_save_rejects_invalid_and_load_uses_canonical_name(
        tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.config import Profile, profiles_dir

    profiles = profiles_dir()
    profiles.mkdir(parents=True, exist_ok=True)
    Profile(name="default", src_lang="French").save()
    default_path = profiles / "default.json"
    before = default_path.read_text(encoding="utf-8")

    for bad in ("a..b", "../escape", "bad/name", "", "x" * 65):
        with pytest.raises(ValueError):
            Profile(name=bad).save()
    assert default_path.read_text(encoding="utf-8") == before

    default_path.write_text(json.dumps({
        "name": "../../escape", "src_lang": "Sentinel",
    }), encoding="utf-8")
    loaded = Profile.load("default")
    assert loaded.name == "default"
    assert loaded.src_lang == "Sentinel"

    (profiles / "game.json").write_text(json.dumps({
        "name": "other", "src_lang": "German",
    }), encoding="utf-8")
    loaded_game = Profile.load("game")
    assert loaded_game.name == "game"
    assert loaded_game.src_lang == "German"

    (profiles / "good.json").write_text(json.dumps({
        "name": "good",
    }), encoding="utf-8")
    assert Profile.load("good").name == "good"


def test_bug009_valid_space_and_unicode_names_still_work(controller):
    controller.createProfile("Jeu été")
    assert controller.activeProfile == "Jeu été"
    controller.renameProfile("Jeu été", "Jeu été 2")
    assert controller.activeProfile == "Jeu été 2"
    controller.duplicateProfile("Jeu été 2")
    assert "Jeu été 2-copy" in controller.profiles.names
    assert controller.switchProfile("default") is True
    assert controller.activeProfile == "default"


# ── BUG-005: switchProfile success reporting / engine ack ──────────────────

def test_bug005_controller_switch_profile_returns_bool(controller):
    assert controller.switchProfile("missing") is False
    assert controller.switchProfile("a..b") is False
    assert controller.activeProfile == "default"
    assert controller.switchProfile("default") is True

    controller.createProfile("game")
    assert controller.switchProfile("default") is True
    assert controller.activeProfile == "default"
    assert controller.switchProfile("game") is True
    assert controller.activeProfile == "game"


def test_bug005_engine_switch_profile_reports_rejections():
    noop_ctrl = EngineStub(switch_mode="ignore")
    noop_engine = _engine(noop_ctrl)
    responses = noop_engine.handle_line(
        _req("switch_profile", id="sp-noop", name="game"))
    assert responses[0]["type"] == "error"
    assert responses[0]["id"] == "sp-noop"
    assert noop_ctrl.activeProfile == "default"

    false_ctrl = EngineStub(switch_mode="false")
    false_engine = _engine(false_ctrl)
    responses = false_engine.handle_line(
        _req("switch_profile", id="sp-false", name="game"))
    assert responses[0]["type"] == "error"
    assert responses[0]["id"] == "sp-false"

    accept_ctrl = EngineStub(switch_mode="accept")
    accept_engine = _engine(accept_ctrl)
    responses = accept_engine.handle_line(
        _req("switch_profile", id="sp-ok", name="Elden Ring"))
    assert responses[0]["type"] == "ack"
    assert responses[0]["id"] == "sp-ok"
    assert responses[0]["profile"] == "Elden Ring"


def test_bug005_engine_switch_profile_real_controller(controller):
    controller.createProfile("game")
    assert controller.switchProfile("default") is True
    eng = _engine(controller)

    responses = eng.handle_line(
        _req("switch_profile", id="sp-missing", name="missing"))
    assert responses[0]["type"] == "error"
    assert responses[0]["id"] == "sp-missing"
    assert controller.activeProfile == "default"

    responses = eng.handle_line(
        _req("switch_profile", id="sp-game", name="game"))
    assert responses[0]["type"] == "ack"
    assert responses[0]["id"] == "sp-game"
    assert responses[0]["profile"] == "game"
    assert controller.activeProfile == "game"


# ── BUG-012: targeted overlay commits preserve profile-editor drafts ───────

def test_bug012_profile_editor_commit_values_preserves_drafts_and_coerces(qapp):
    from crescent.config import AppConfig, Profile, Region
    from crescent.ui.editors import ProfileEditor

    cfg = AppConfig()
    profile = Profile(
        name="p", region=Region(0, 0, 100, 50),
        overlay_anchor="below", overlay_offset_x=10, overlay_offset_y=20,
        overlay_font_pt=22,
    )
    editor = ProfileEditor(profile, cfg)
    editor.setValue("dst_lang", "French")
    editor.setValue("game_context", "secret draft")
    assert editor.dirty is True

    editor.commitValues({
        "overlay_anchor": "manual",
        "overlay_offset_x": "320",
        "overlay_offset_y": 520.0,
        "overlay_font_pt": "18",
        "overlay_show_edges": "true",
        "overlay_plate_opacity": "0.4",
        "overlay_text_color": " #fff ",
    })

    assert editor.values["dst_lang"] == "French"
    assert editor.values["game_context"] == "secret draft"
    assert editor._profile.dst_lang == "French"
    assert editor._profile.game_context == "secret draft"
    assert editor.dirty is True

    assert editor.values["overlay_anchor"] == "manual"
    assert editor.values["overlay_offset_x"] == 320
    assert editor.values["overlay_offset_y"] == 520
    assert editor.values["overlay_font_pt"] == 18
    assert editor.values["overlay_show_edges"] is True
    assert editor.values["overlay_plate_opacity"] == pytest.approx(0.4)
    assert editor.values["overlay_text_color"] == "#fff"

    assert profile.overlay_anchor == "manual"
    assert profile.overlay_offset_x == 320
    assert profile.overlay_offset_y == 520
    assert profile.overlay_font_pt == 18
    assert profile.overlay_show_edges is True
    assert profile.overlay_plate_opacity == pytest.approx(0.4)
    assert profile.overlay_text_color == "#fff"

    assert editor._baseline["overlay_anchor"] == "manual"
    assert editor._baseline["overlay_offset_x"] == 320
    assert editor._baseline["overlay_offset_y"] == 520
    assert editor._baseline["overlay_font_pt"] == 18
    assert editor._baseline["overlay_show_edges"] is True
    assert editor._baseline["dst_lang"] == ""
    assert editor._baseline["game_context"] == ""


def test_bug012_overlay_controls_preserve_profile_drafts(
        controller, monkeypatch):
    from crescent.config import Profile
    from crescent.ui import selector as sel_mod

    controller.profile.overlay_anchor = "manual"
    controller.profile.overlay_offset_x = 10
    controller.profile.overlay_offset_y = 20
    controller.profile.overlay_font_pt = 22
    controller.profile.save()
    controller.profileEditor.reload(controller.profile)
    controller.profileEditor.setValue("dst_lang", "French")
    controller.profileEditor.setValue("game_context", "unsaved context")
    assert controller.profileEditor.dirty is True

    assert controller.nudgeOverlay(5, -3)
    assert controller.profileEditor.values["dst_lang"] == "French"
    assert controller.profileEditor.values["game_context"] == "unsaved context"
    assert controller.profileEditor.dirty is True
    assert controller.profile.overlay_offset_x == 15
    assert controller.profile.overlay_offset_y == 17
    assert controller.profileEditor.values["overlay_offset_x"] == 15
    assert controller.profileEditor.values["overlay_offset_y"] == 17
    assert controller.profileEditor._baseline["overlay_offset_x"] == 15
    assert controller.profileEditor._baseline["overlay_offset_y"] == 17
    loaded = Profile.load("default")
    assert loaded.overlay_offset_x == 15
    assert loaded.overlay_offset_y == 17
    assert loaded.dst_lang == ""

    assert controller.setOverlayAnchor("top")
    assert controller.profile.overlay_anchor == "top"
    assert controller.profileEditor.values["overlay_anchor"] == "top"
    assert controller.profileEditor._baseline["overlay_anchor"] == "top"
    assert controller.profileEditor.values["dst_lang"] == "French"
    assert controller.profileEditor.values["game_context"] == "unsaved context"
    assert controller.profileEditor.dirty is True

    assert controller.setOverlayFontPt(18) == 18
    assert controller.profile.overlay_font_pt == 18
    assert controller.profileEditor.values["overlay_font_pt"] == 18
    assert controller.profileEditor._baseline["overlay_font_pt"] == 18
    assert controller.profileEditor.values["dst_lang"] == "French"
    assert controller.profileEditor.dirty is True
    loaded = Profile.load("default")
    assert loaded.overlay_font_pt == 18
    assert loaded.overlay_anchor == "top"

    monkeypatch.setattr(
        sel_mod, "pick_overlay_position", lambda initial=None: (500, 620))
    controller.pickOverlayPosition()
    assert controller.profile.overlay_anchor == "manual"
    assert controller.profile.overlay_offset_x == (
        500 - controller.profile.region.x)
    assert controller.profile.overlay_offset_y == (
        620 - controller.profile.region.y)
    assert controller.profileEditor.values["dst_lang"] == "French"
    assert controller.profileEditor.values["game_context"] == "unsaved context"
    assert controller.profileEditor.dirty is True

    # A real profile switch still reloads the editor and clears the draft.
    controller.createProfile("other")
    assert controller.activeProfile == "other"
    assert controller.profileEditor.dirty is False
    assert controller.profileEditor.values["dst_lang"] == ""


# ── BUG-013: engine ocr_once no-op handling and single-pending correlation ──

def test_bug013_noop_trigger_returns_immediate_error_without_pending():
    ctrl = EngineStub(busy_on_trigger=False)
    eng = _engine(ctrl)

    responses = eng.handle_line(_req("ocr_once", id="noop-1"))

    assert len(responses) == 1
    assert responses[0]["type"] == "error"
    assert responses[0]["id"] == "noop-1"
    assert eng._pending == {}
    assert ctrl._triggers == 1

    ctrl.translationReady.emit()
    assert [m for m in eng.emitted
            if m["type"] in ("result", "error")] == []


def test_bug013_two_noop_requests_both_error_and_stay_empty():
    ctrl = EngineStub(busy_on_trigger=False)
    eng = _engine(ctrl)

    first = eng.handle_line(_req("ocr_once", id="noop-a"))
    second = eng.handle_line(_req("ocr_once", id="noop-b"))

    assert first[0]["type"] == "error"
    assert first[0]["id"] == "noop-a"
    assert second[0]["type"] == "error"
    assert second[0]["id"] == "noop-b"
    assert eng._pending == {}
    assert ctrl._triggers == 2

    ctrl.translationReady.emit()
    assert [m for m in eng.emitted
            if m["type"] in ("result", "error")] == []


def test_bug013_valid_ocr_once_acks_then_single_result_with_correct_id():
    ctrl = EngineStub(busy_on_trigger=True)
    eng = _engine(ctrl)

    responses = eng.handle_line(_req("ocr_once", id="cap-1"))
    assert responses[0]["type"] == "ack"
    assert responses[0]["id"] == "cap-1"
    assert len(eng._pending) == 1

    # A second request while the first is pending is rejected, never queued.
    second = eng.handle_line(_req("ocr_once", id="cap-2"))
    assert second[0]["type"] == "error"
    assert second[0]["id"] == "cap-2"
    assert len(eng._pending) == 1

    ctrl.translationReady.emit()
    results = [m for m in eng.emitted if m["type"] == "result"]
    assert [m["id"] for m in results] == ["cap-1"]
    assert eng._pending == {}

    # Unsolicited duplicate ready must not invent another result.
    ctrl.translationReady.emit()
    assert len([m for m in eng.emitted if m["type"] == "result"]) == 1


def test_bug013_pending_rejects_second_even_when_controller_not_busy():
    ctrl = EngineStub(busy_on_trigger=False, settling_on_trigger=True)
    eng = _engine(ctrl)

    first = eng.handle_line(_req("ocr_once", id="settle-1"))
    assert first[0]["type"] == "ack"
    assert first[0]["id"] == "settle-1"
    assert ctrl.busy is False
    assert len(eng._pending) == 1

    second = eng.handle_line(_req("ocr_once", id="settle-2"))
    assert second[0]["type"] == "error"
    assert second[0]["id"] == "settle-2"
    assert len(eng._pending) == 1

    ctrl.translationReady.emit()
    results = [m for m in eng.emitted if m["type"] == "result"]
    assert [m["id"] for m in results] == ["settle-1"]
    assert eng._pending == {}


@pytest.mark.parametrize(
    "kwargs",
    [{"region_valid": False}, {"region_stale": True}],
)
def test_bug013_region_preconditions_reject_without_enqueueing(kwargs):
    ctrl = EngineStub(**kwargs)
    eng = _engine(ctrl)

    responses = eng.handle_line(_req("ocr_once", id="pre-1"))

    assert responses[0]["type"] == "error"
    assert responses[0]["id"] == "pre-1"
    assert "region" in responses[0]["message"].lower()
    assert eng._pending == {}
    assert ctrl._triggers == 0

    ctrl.translationReady.emit()
    assert [m for m in eng.emitted if m["type"] == "result"] == []


def test_bug013_real_headless_stale_region_errors_not_hangs(controller):
    from crescent.config import Region

    controller.profile.region = Region(10, 10, 100, 50)
    controller.profile.region_window_local = True
    controller.profile.save()
    assert controller.regionStale is True
    eng = _engine(controller)

    responses = eng.handle_line(_req("ocr_once", id="stale-real"))

    assert responses[0]["type"] == "error"
    assert responses[0]["id"] == "stale-real"
    assert eng._pending == {}
