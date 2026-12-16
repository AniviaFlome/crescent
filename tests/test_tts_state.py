"""Standalone tests for the Qt-free TTS/Piper controller state."""
from __future__ import annotations

import importlib
from types import SimpleNamespace

from crescent.tts.state import TtsState


def _voices_mod():
    return importlib.import_module("crescent.tts.voices")


def _make_state(monkeypatch, *, cfg=None):
    voices = _voices_mod()
    monkeypatch.setattr(voices, "engine_diagnostics", lambda: {
        "engines": ["espeak-ng"],
        "available_engines": ["espeak-ng"],
        "optional": {
            "piper": {"available": False, "error": "piper missing"},
            "edge-tts": {"available": False, "error": "edge missing"},
        },
    })
    monkeypatch.setattr(voices, "piper_available", lambda: False)
    monkeypatch.setattr(voices, "piper_voices_dir", lambda: "/tmp/piper")
    monkeypatch.setenv("CRESCENT_PIPER_BASE_URL", "https://mirror.test")

    if cfg is None:
        cfg = SimpleNamespace(
            tts_engine="auto",
            tts_voice="",
            tts_rate=175,
            tts_duck_audio=False,
            tts_duck_volume=30,
            tts_auto_read=False,
            tts_target="translation",
        )
    events: dict[str, list] = {
        "toast": [],
        "tts_changed": [],
        "piper_changed": [],
        "schedule": [],
        "cancel": [],
        "speak": [],
        "stop": [],
        "voices": [],
        "piper_list": [],
        "piper_download": [],
        "piper_import": [],
        "piper_remove": [],
        "piper_cancel": [],
        "report": [],
    }
    runtime = {"shutdown": False, "last_src": "", "last_dst": ""}
    state = TtsState(
        get_cfg=lambda: cfg,
        get_last_src=lambda: runtime["last_src"],
        get_last_dst=lambda: runtime["last_dst"],
        is_shutdown=lambda: runtime["shutdown"],
        toast=events["toast"].append,
        tts_changed=lambda: events["tts_changed"].append(True),
        piper_changed=lambda: events["piper_changed"].append(True),
        schedule_piper_changed=lambda: events["schedule"].append(True),
        cancel_piper_changed=lambda: events["cancel"].append(True),
        emit_speak=lambda rid, text, opts: events["speak"].append(
            (rid, text, opts)),
        emit_stop=lambda: events["stop"].append(True),
        emit_voices=lambda rid, lang: events["voices"].append((rid, lang)),
        emit_piper_list=lambda rid: events["piper_list"].append(rid),
        emit_piper_download=lambda rid, vid, src: events[
            "piper_download"].append((rid, vid, src)),
        emit_piper_import=lambda rid, path, vid: events[
            "piper_import"].append((rid, path, vid)),
        emit_piper_remove=lambda rid, vid: events[
            "piper_remove"].append((rid, vid)),
        emit_piper_cancel=lambda: events["piper_cancel"].append(True),
        refresh_report=lambda: events["report"].append(True),
    )
    return state, cfg, runtime, events


def test_tts_state_init_speak_stale_and_auto_read(monkeypatch):
    state, cfg, runtime, events = _make_state(monkeypatch)
    assert state.engines == ["espeak-ng"]
    assert state.available_engines == ["espeak-ng"]
    assert state.piper_available is False
    assert state.piper_managed_dir == "/tmp/piper"
    assert state.piper_base_url == "https://mirror.test"
    assert state.piper_status == "unknown"
    assert "edge missing" in state.status_summary()

    cfg.tts_engine = "edge-tts"
    cfg.tts_voice = "ja-JP-NanamiNeural"
    cfg.tts_rate = 220
    cfg.tts_duck_audio = True
    cfg.tts_duck_volume = 25
    state.speak_text("hello")
    assert state.speaking is True
    req_id, text, options = events["speak"][-1]
    assert text == "hello"
    assert options == {
        "engine": "edge-tts",
        "voice": "ja-JP-NanamiNeural",
        "rate": 220,
        "duck": True,
        "duck_volume": 25,
    }
    assert events["tts_changed"]

    # Stale result IDs are ignored; current failures clear speaking + toast.
    state.on_tts_speak_ready(req_id - 1, False, "edge-tts", "stale")
    assert state.speaking is True
    assert not events["toast"]
    state.on_tts_speak_ready(req_id, False, "edge-tts", "offline")
    assert state.speaking is False
    assert state.error == "offline"
    assert events["toast"][-1] == "Speech failed: offline"

    # speak_text falls back to last destination; empty input toasts only.
    runtime["last_dst"] = "last line"
    state.speak_text("  ")
    assert events["speak"][-1][1] == "last line"
    runtime["last_dst"] = ""
    before = len(events["speak"])
    state.speak_text(" ")
    assert len(events["speak"]) == before
    assert "Nothing to speak" in events["toast"][-1]

    # Auto-read uses the supplied callback (so controller monkeypatches work).
    cfg.tts_auto_read = True
    cfg.tts_target = "source"
    spoken: list[str] = []
    state.auto_speak("source line", "translated line", spoken.append)
    assert spoken == ["source line"]
    cfg.tts_auto_read = False
    state.auto_speak("ignored", "ignored", spoken.append)
    assert spoken == ["source line"]

    # speak_current follows config target and falls back to either slot.
    cfg.tts_target = "source"
    runtime["last_src"] = ""
    runtime["last_dst"] = "dst only"
    state.speak_current()
    assert events["speak"][-1][1] == "dst only"
    forwarded: list[str] = []
    state.speak_current(forwarded.append)
    assert forwarded == ["dst only"]

    # stop_speaking invalidates in-flight request and emits stop.
    speak_mod = importlib.import_module("crescent.tts.speak")
    stopped: list[bool] = []
    monkeypatch.setattr(speak_mod, "stop", lambda: stopped.append(True))
    old_id = state.speak_req_id
    state.speak_text("again")
    state.stop_speaking()
    assert state.speak_req_id == old_id + 2
    assert state.speaking is False
    assert events["stop"]
    assert stopped == [True]


def test_tts_state_voice_refresh_snapshots_and_shutdown(monkeypatch):
    state, _cfg, runtime, events = _make_state(monkeypatch)
    state.refresh_tts_voices()
    voice_id, lang = events["voices"][-1]
    list_id = events["piper_list"][-1]
    assert lang == ""
    state.on_tts_voices(voice_id - 1, {"voices": [{"id": "stale"}]})
    assert state.voices == []
    state.on_tts_voices(voice_id, {
        "voices": [{"id": "en"}, "raw-voice", None],
        "engines": ["espeak-ng", "piper"],
        "available_engines": ["espeak-ng", "edge-tts"],
        "optional": {"edge-tts": {"available": False, "error": "edge gone"}},
        "error": "partial discovery error",
    })
    assert [v["id"] for v in state.voices] == ["en", "raw-voice"]
    assert state.engines == ["espeak-ng", "piper"]
    assert state.available_engines == ["espeak-ng", "edge-tts"]
    assert state.error == "partial discovery error"
    assert "edge gone" in state.status_summary()
    assert events["report"]
    assert state.voices_snapshot() is not state.voices
    assert state.voices_snapshot()[0] is not state.voices[0]

    state.on_tts_voices(list_id + 100, {"voices": [{"id": "wrong"}]})
    assert state.voices[0]["id"] == "en"

    runtime["shutdown"] = True
    state.refresh_tts_voices()
    state.refresh_piper_voices()
    assert state.voices_req_id == voice_id
    assert state.piper_list_id == list_id
    state.on_tts_voices(voice_id, {"voices": [{"id": "late"}]})
    assert state.voices[0]["id"] == "en"
    runtime["shutdown"] = False
    state.reset_for_shutdown()
    assert state.piper_busy is False
    assert state.piper_operation == ""
    assert state.speaking is False


def test_tts_state_piper_lifecycle_progress_errors_and_coalescing(monkeypatch):
    state, _cfg, runtime, events = _make_state(monkeypatch)
    state.refresh_piper_voices()
    list_id = events["piper_list"][-1]
    snapshot = {
        "available": True,
        "status": "ready",
        "error": "",
        "managed_dir": "/managed",
        "cache_dir": "/cache",
        "base_url": "https://base",
        "voices": [{
            "id": "/managed/en_US-test-medium.onnx",
            "name": "en_US-test-medium",
            "engine": "piper",
        }],
    }
    state.on_piper_list(list_id, snapshot)
    assert state.piper_available is True
    assert state.piper_status == "ready"
    assert state.piper_managed_dir == "/managed"
    assert state.piper_cache_dir == "/cache"
    assert state.piper_base_url == "https://base"
    assert state.piper_voices_snapshot()[0]["name"] == "en_US-test-medium"

    assert state.download_piper_voice("") is False
    assert state.download_piper_voice("https://bad") is False
    assert state.piper_error

    assert state.download_piper_voice(
        "https://mirror.test/en_US-lessac-medium.onnx") is True
    dl_id, vid, src = events["piper_download"][-1]
    assert vid == "en_US-lessac-medium"
    assert src == "https://mirror.test/en_US-lessac-medium.onnx"
    assert state.piper_busy is True
    assert state.piper_operation == "download"
    assert state.download_piper_voice("other") is False
    assert state.import_piper_voice("/tmp/x.onnx") is False
    assert state.remove_piper_voice("other") is False

    state.on_piper_progress(dl_id - 1, 0.8, "stale")
    assert state.piper_progress == 0.0
    assert not events["schedule"]
    state.on_piper_progress(dl_id, 1.5, "Downloading")
    assert state.piper_progress == 1.0
    assert state.piper_stage == "Downloading"
    assert events["schedule"]

    state.on_piper_download_ready(dl_id - 1, True, "stale", snapshot)
    assert state.piper_busy is True
    state.on_piper_download_ready(dl_id, False, "download failed", snapshot)
    assert state.piper_busy is False
    assert state.piper_operation == ""
    assert state.piper_error == "download failed"
    assert events["cancel"]
    assert events["toast"][-1] == "download failed"

    # Successful download installs Piper voices into TTS voices while keeping
    # non-Piper entries.
    state.voices = [{"id": "en", "engine": "espeak-ng"}]
    assert state.download_piper_voice("en_US-lessac-medium") is True
    dl_id2 = events["piper_download"][-1][0]
    state.on_piper_download_ready(dl_id2, True, "", snapshot)
    assert state.piper_error == ""
    assert state.piper_progress == 1.0
    assert [v.get("engine") for v in state.voices] == [
        "espeak-ng", "piper"]

    assert state.import_piper_voice("/tmp/model.onnx", "custom") is True
    imp_id, path, voice_id = events["piper_import"][-1]
    assert (path, voice_id) == ("/tmp/model.onnx", "custom")
    state.on_piper_import_ready(imp_id, True, "Imported", snapshot)
    assert state.piper_busy is False

    assert state.remove_piper_voice("en_US-lessac-medium") is True
    rm_id = events["piper_remove"][-1][0]
    empty = dict(snapshot, voices=[])
    state.on_piper_remove_ready(rm_id, True, "Removed", empty)
    assert state.piper_busy is False
    assert not any(v.get("engine") == "piper" for v in state.voices)

    assert state.download_piper_voice("en_US-lessac-medium") is True
    busy_id = events["piper_download"][-1][0]
    state.cancel_piper_operation()
    assert state.piper_stage == "Cancelling…"
    assert events["piper_cancel"]
    state.on_piper_list(state.piper_list_id, {"busy": True, "error": ""})
    assert "already running" in state.piper_error
    state.on_piper_download_ready(busy_id, False, "cancelled", empty)
    assert state.piper_error == "cancelled"
    state.on_piper_list(state.piper_list_id, {
        "busy": False, "status": "ready", "available": True,
        "voices": [], "error": "",
    })
    assert state.piper_status == "ready"
    assert state.piper_error == ""

    assert state.download_piper_voice("en_US-lessac-medium") is True
    busy_id = events["piper_download"][-1][0]
    state.cancel_piper_operation()
    runtime["shutdown"] = True
    state.on_piper_progress(busy_id, 0.5, "late")
    state.on_piper_download_ready(busy_id, True, "late", snapshot)
    assert state.piper_busy is True
    assert state.piper_stage == "Cancelling…"


def test_tts_state_capability_and_report_contract(monkeypatch):
    state, _cfg, _runtime, events = _make_state(monkeypatch)
    inputs = state.capability_inputs()
    assert inputs == {
        "tts_engines": ["espeak-ng"],
        "tts_available_engines": ["espeak-ng"],
        "tts_optional": {
            "piper": {"available": False, "error": "piper missing"},
            "edge-tts": {"available": False, "error": "edge missing"},
        },
        "piper_available": False,
        "edge_available": False,
        "piper_hint": "piper missing",
        "edge_hint": "edge missing",
    }
    assert state.report_line() == (
        "TTS: engines=espeak-ng, piper=missing, edge-tts=missing, "
        "voices=0, piper_voices=0"
    )
    state.apply_capability_data({"unrelated": True})
    assert state.engines == ["espeak-ng"]
    state.apply_capability_data({
        "tts_engines": ["piper"],
        "tts_available_engines": ["piper", "edge-tts"],
        "tts_optional": {
            "piper": {"available": True, "error": ""},
            "edge-tts": {"available": True, "error": ""},
        },
        "piper_available": True,
    })
    assert state.engines == ["piper"]
    assert state.piper_available is True
    assert state.capability_inputs()["edge_available"] is True
    assert "piper=ready" in state.report_line()
    assert "edge-tts=ready" in state.report_line()

    # When optional status is missing, summary probes the voice module lazily.
    state.optional = {}
    voices = _voices_mod()
    monkeypatch.setattr(voices, "piper_available", lambda: True)
    monkeypatch.setattr(voices, "edge_tts_available", lambda *a, **k: False)
    summary = state.status_summary()
    assert "Piper: available" in summary
    assert "edge-tts is not installed" in summary
    assert events["report"] == []
