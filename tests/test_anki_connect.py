"""AnkiConnect contract + enhanced configurable note integration tests."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from crescent.anki import connect


class _FakeResp:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _patch_urlopen(monkeypatch, payload):
    def fake(req, timeout=None):
        return _FakeResp(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)


def _capture_urlopen(monkeypatch, payload):
    captured: dict = {}

    def fake(req, timeout=None):
        captured["url"] = req.full_url
        captured["timeout"] = timeout
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return captured


def test_add_note_success(monkeypatch):
    _patch_urlopen(monkeypatch, {"result": 1498938935, "error": None})
    out = connect.add_note(deck="Default", front="犬", back="dog")
    assert out["result"] == 1498938935


def test_add_note_surfaces_anki_error(monkeypatch):
    _patch_urlopen(monkeypatch, {"result": None, "error": "deck was not found"})
    with pytest.raises(RuntimeError, match="deck was not found") as excinfo:
        connect.add_note(deck="Nope", front="犬", back="dog")
    message = str(excinfo.value)
    assert "Create it in Anki" in message
    assert "Settings" in message


def test_add_note_legacy_payload_keeps_defaults(monkeypatch):
    captured = _capture_urlopen(
        monkeypatch, {"result": 11, "error": None})
    out = connect.add_note(front="犬", back="dog")
    assert out["result"] == 11
    params = captured["body"]["params"]
    assert captured["body"]["action"] == "addNote"
    note = params["note"]
    assert note["deckName"] == "Default"
    assert note["modelName"] == "Basic"
    assert note["fields"] == {"Front": "犬", "Back": "dog"}
    assert note["tags"] == ["crescent"]
    assert "options" not in params
    assert captured["url"] == connect.DEFAULT_HOST


def test_add_note_custom_model_fields_tags_context_and_options(monkeypatch):
    captured = _capture_urlopen(
        monkeypatch, {"result": 222, "error": None})
    out = connect.add_note(
        deck="Game",
        model="Sentence",
        front="犬",
        back="dog",
        tags=["jp", "game", "jp", ""],
        host="  http://127.0.0.1:9999  ",
        front_field="Expression",
        back_field="Meaning",
        extra_fields={
            "Context": "前の文\n犬",
            "Expression": "ignore-reserved",
        },
        allow_duplicate=False,
        duplicate_scope="deck",
        timeout=4.5,
    )
    assert out["result"] == 222
    assert captured["url"] == "http://127.0.0.1:9999"
    assert captured["timeout"] == 4.5
    params = captured["body"]["params"]
    note = params["note"]
    assert note["deckName"] == "Game"
    assert note["modelName"] == "Sentence"
    assert note["fields"] == {
        "Expression": "犬",
        "Meaning": "dog",
        "Context": "前の文\n犬",
    }
    assert note["tags"] == ["jp", "game"]
    assert params["options"] == {
        "allowDuplicate": False,
        "duplicateScope": "deck",
    }


def test_add_note_allow_duplicates_and_empty_tags(monkeypatch):
    captured = _capture_urlopen(
        monkeypatch, {"result": 333, "error": None})
    connect.add_note(
        front="犬", back="dog", tags=[], allow_duplicate=True,
        duplicate_scope="collection")
    params = captured["body"]["params"]
    assert params["note"]["tags"] == []
    assert params["options"] == {
        "allowDuplicate": True,
        "duplicateScope": "collection",
    }


def test_add_note_rejects_same_front_and_back_field(monkeypatch):
    _patch_urlopen(monkeypatch, {"result": 1, "error": None})
    with pytest.raises(ValueError, match="must be different"):
        connect.add_note(front="a", back="b", front_field="Text",
                         back_field="Text")


def test_add_note_duplicate_error_is_actionable(monkeypatch):
    _patch_urlopen(monkeypatch, {
        "result": None,
        "error": "cannot create note because it is a duplicate",
    })
    with pytest.raises(RuntimeError, match="(?i)duplicate") as excinfo:
        connect.add_note(deck="Game", front="犬", back="dog")
    message = str(excinfo.value)
    assert "Game" in message
    assert "Allow" in message
    assert "Settings" in message


def test_invoke_connection_refused_is_actionable(monkeypatch):
    def fake(req, timeout=None):
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    with pytest.raises(RuntimeError, match="(?i)connection refused") as excinfo:
        connect.invoke("version", host="http://127.0.0.1:8765")
    message = str(excinfo.value)
    assert "AnkiConnect" in message
    assert "add-on" in message
    assert "Settings" in message


def test_invoke_timeout_is_actionable(monkeypatch):
    def fake(req, timeout=None):
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    with pytest.raises(RuntimeError, match="(?i)timed out") as excinfo:
        connect.invoke("version", host="http://127.0.0.1:8765")
    assert "host/port" in str(excinfo.value)


def test_invoke_invalid_json_is_actionable(monkeypatch):
    monkeypatch.setattr(
        urllib.request, "urlopen",
        lambda req, timeout=None: _FakeResp(b"<html>not json</html>"))
    with pytest.raises(RuntimeError, match="Invalid response"):
        connect.invoke("version")


def _patch_actions(monkeypatch, actions_seen, results):
    def fake(req, timeout=None):
        body = json.loads(req.data.decode("utf-8"))
        actions_seen.append(body)
        action = body["action"]
        if action not in results:
            return _FakeResp(json.dumps({
                "result": None, "error": f"unknown action {action}"}).encode())
        return _FakeResp(json.dumps({
            "result": results[action], "error": None}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)


def test_connection_helpers_query_anki_actions(monkeypatch):
    seen: list[dict] = []
    _patch_actions(monkeypatch, seen, {
        "version": 6,
        "deckNames": ["Default", "Game"],
        "modelNames": ["Basic", "Sentence"],
        "modelFieldNames": ["Expression", "Meaning", "Context"],
    })
    assert connect.version(host="http://127.0.0.1:8765") == 6
    assert connect.deckNames(host="http://127.0.0.1:8765") == ["Default", "Game"]
    assert connect.modelNames(host="http://127.0.0.1:8765") == ["Basic", "Sentence"]
    assert connect.modelFieldNames(
        "Sentence", host="http://127.0.0.1:8765"
    ) == ["Expression", "Meaning", "Context"]
    assert [item["action"] for item in seen] == [
        "version", "deckNames", "modelNames", "modelFieldNames"]
    assert seen[-1]["params"] == {"modelName": "Sentence"}
    # snake_case aliases stay available
    assert connect.deck_names(host="http://127.0.0.1:8765") == ["Default", "Game"]


def test_connection_test_success_validates_deck_model_fields(monkeypatch):
    seen: list[dict] = []
    _patch_actions(monkeypatch, seen, {
        "version": 6,
        "deckNames": ["Default", "Game"],
        "modelNames": ["Basic", "Sentence"],
        "modelFieldNames": ["Expression", "Meaning", "Context"],
    })
    info = connect.test_connection(
        host="http://127.0.0.1:8765",
        deck="game",
        model="sentence",
        front_field="expression",
        back_field="meaning",
        extra_fields={"Context": ""},
    )
    assert info["ok"] is True
    assert info["version"] == 6
    assert info["deck"] == "Game"
    assert info["model"] == "Sentence"
    assert info["fields"] == ["Expression", "Meaning", "Context"]
    assert "AnkiConnect 6 reachable" in info["message"]
    assert "Game" in info["message"]
    assert "Sentence" in info["message"]


@pytest.mark.parametrize(
    ("kwargs", "needle", "available"),
    [
        ({"deck": "Missing"}, "Missing", "Available decks: Default, Game"),
        ({"model": "Missing"}, "Missing", "Available note types: Basic, Sentence"),
        ({"model": "Sentence", "front_field": "Nope"},
         "Nope", "Available fields: Expression, Meaning, Context"),
        ({"model": "Sentence", "back_field": "Nope"},
         "Nope", "Available fields: Expression, Meaning, Context"),
        ({"model": "Sentence", "extra_fields": ["Nope"]},
         "Nope", "Available fields: Expression, Meaning, Context"),
    ],
)
def test_connection_test_missing_config_is_actionable(
        monkeypatch, kwargs, needle, available):
    seen: list[dict] = []
    _patch_actions(monkeypatch, seen, {
        "version": 6,
        "deckNames": ["Default", "Game"],
        "modelNames": ["Basic", "Sentence"],
        "modelFieldNames": ["Expression", "Meaning", "Context"],
    })
    with pytest.raises(RuntimeError, match=needle) as excinfo:
        connect.test_connection(
            host="http://127.0.0.1:8765",
            deck=kwargs.get("deck", "Default"),
            model=kwargs.get("model", "Basic"),
            front_field=kwargs.get("front_field", "Front"),
            back_field=kwargs.get("back_field", "Back"),
            extra_fields=kwargs.get("extra_fields"),
        )
    message = str(excinfo.value)
    assert available in message
    assert "Settings" in message


def test_config_fields_roundtrip_defaults_and_coercion(tmp_path, monkeypatch):
    from crescent import config
    from crescent.config import AppConfig

    monkeypatch.setattr(config, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path / "profiles")

    defaults = AppConfig()
    assert defaults.anki_host == "http://127.0.0.1:8765"
    assert defaults.anki_deck == "Default"
    assert defaults.anki_model == "Basic"
    assert defaults.anki_front_field == "Front"
    assert defaults.anki_back_field == "Back"
    assert defaults.anki_tags == ["crescent"]
    assert defaults.anki_context_enabled is False
    assert defaults.anki_context_field == "Context"
    assert defaults.anki_context_content == "both"
    assert defaults.anki_duplicate_policy == "prevent"

    cfg = AppConfig(
        anki_host=" http://127.0.0.1:9999 ",
        anki_deck="Game",
        anki_model="Sentence",
        anki_front_field="Expression",
        anki_back_field="Meaning",
        anki_tags=[" jp ", "game", "JP", ""],
        anki_context_enabled=True,
        anki_context_field="Notes",
        anki_context_content="sentence",
        anki_duplicate_policy="allow",
    )
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.anki_host == "http://127.0.0.1:9999"
    assert loaded.anki_deck == "Game"
    assert loaded.anki_model == "Sentence"
    assert loaded.anki_front_field == "Expression"
    assert loaded.anki_back_field == "Meaning"
    assert loaded.anki_tags == ["jp", "game"]
    assert loaded.anki_context_enabled is True
    assert loaded.anki_context_field == "Notes"
    assert loaded.anki_context_content == "sentence"
    assert loaded.anki_duplicate_policy == "allow"

    coerced = AppConfig.from_dict({
        "anki_model": "  ",
        "anki_deck": "",
        "anki_front_field": "Text",
        "anki_back_field": "text",
        "anki_tags": "alpha, beta, Alpha, ",
        "anki_context_content": "all",
        "anki_duplicate_policy": "allow_duplicates",
    })
    assert coerced.anki_model == "Basic"
    assert coerced.anki_deck == "Default"
    assert coerced.anki_front_field == "Text"
    assert coerced.anki_back_field == "Back"
    assert coerced.anki_tags == ["alpha", "beta"]
    assert coerced.anki_context_content == "both"
    assert coerced.anki_duplicate_policy == "allow"


def test_logging_safe_config_summary_includes_anki_fields():
    from crescent.config import AppConfig
    from crescent.logging_setup import _safe_config_summary

    cfg = AppConfig(
        anki_deck="Game",
        anki_model="Sentence",
        anki_front_field="Expression",
        anki_back_field="Meaning",
        anki_tags=["jp"],
        anki_context_enabled=True,
        anki_context_field="Notes",
        anki_context_content="sentence",
        anki_duplicate_policy="allow",
    )
    summary = _safe_config_summary(cfg)
    assert summary["anki_deck"] == "Game"
    assert summary["anki_model"] == "Sentence"
    assert summary["anki_front_field"] == "Expression"
    assert summary["anki_back_field"] == "Meaning"
    assert summary["anki_tags"] == ["jp"]
    assert summary["anki_context_enabled"] is True
    assert summary["anki_context_field"] == "Notes"
    assert summary["anki_context_content"] == "sentence"
    assert summary["anki_duplicate_policy"] == "allow"
    assert "anki_host" not in summary


def test_worker_send_anki_forwards_extended_payload(monkeypatch):
    from crescent.ui.worker import PipelineWorker

    calls: list[dict] = []
    monkeypatch.setattr(
        connect, "add_note",
        lambda **kwargs: calls.append(kwargs) or {"result": 42})
    worker = PipelineWorker(wayland=False)
    ready: list[tuple] = []
    worker.ankiReady.connect(lambda *args: ready.append(args))
    worker.sendAnki(7, {
        "deck": "Game",
        "host": "http://127.0.0.1:8765",
        "front": "犬",
        "back": "dog",
        "model": "Sentence",
        "front_field": "Expression",
        "back_field": "Meaning",
        "tags": ["jp", "game"],
        "extra_fields": {"Context": "prev\n犬"},
        "allow_duplicate": True,
        "duplicate_scope": "deck",
    })
    assert ready == [(7, True, "Sent to Anki")]
    assert calls[0]["deck"] == "Game"
    assert calls[0]["model"] == "Sentence"
    assert calls[0]["front_field"] == "Expression"
    assert calls[0]["back_field"] == "Meaning"
    assert calls[0]["tags"] == ["jp", "game"]
    assert calls[0]["extra_fields"] == {"Context": "prev\n犬"}
    assert calls[0]["allow_duplicate"] is True
    assert calls[0]["duplicate_scope"] == "deck"


def test_worker_send_anki_surfaces_actionable_error(monkeypatch):
    from crescent.ui.worker import PipelineWorker

    def fail(**kwargs):
        raise connect.AnkiConnectError(
            "AnkiConnect error: cannot create note because it is a duplicate "
            "— set Duplicate policy to 'Allow' in Settings.")

    monkeypatch.setattr(connect, "add_note", fail)
    worker = PipelineWorker(wayland=False)
    ready: list[tuple] = []
    worker.ankiReady.connect(lambda *args: ready.append(args))
    worker.sendAnki(8, {"front": "犬", "back": "dog"})
    assert ready[0][0:2] == (8, False)
    assert "duplicate" in ready[0][2].lower()
    assert "Allow" in ready[0][2]


def test_worker_test_anki_forwards_and_reports(monkeypatch):
    from crescent.ui.worker import PipelineWorker

    calls: list[dict] = []
    monkeypatch.setattr(
        connect, "test_connection",
        lambda **kwargs: calls.append(kwargs) or {
            "ok": True,
            "message": "AnkiConnect 6 reachable · deck 'Default'",
        })
    worker = PipelineWorker(wayland=False)
    ready: list[tuple] = []
    worker.ankiTestReady.connect(lambda *args: ready.append(args))
    worker.testAnki(3, {
        "host": "http://draft:8765",
        "deck": "Game",
        "model": "Sentence",
        "front_field": "Expression",
        "back_field": "Meaning",
        "extra_fields": ["Context"],
    })
    assert ready == [(3, True, "AnkiConnect 6 reachable · deck 'Default'")]
    assert calls[0]["host"] == "http://draft:8765"
    assert calls[0]["model"] == "Sentence"
    assert calls[0]["extra_fields"] == ["Context"]

    def fail(**kwargs):
        raise connect.AnkiConnectError(
            "AnkiConnect 6 is reachable, but deck 'Game' was not found.")

    monkeypatch.setattr(connect, "test_connection", fail)
    worker.testAnki(4, {"deck": "Game"})
    assert ready[-1][0:2] == (4, False)
    assert "deck 'Game' was not found" in ready[-1][2]


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()


def test_controller_send_payload_uses_draft_and_context(controller):
    controller.ankiSendRequested.disconnect()
    requests: list[tuple] = []
    controller.ankiSendRequested.connect(lambda *args: requests.append(args))
    controller.settings.setValue("anki_deck", "Game")
    controller.settings.setValue("anki_model", "Sentence")
    controller.settings.setValue("anki_front_field", "Expression")
    controller.settings.setValue("anki_back_field", "Meaning")
    controller.settings.setValue("anki_tags", ["jp", "game"])
    controller.settings.setValue("anki_context_enabled", True)
    controller.settings.setValue("anki_context_field", "Context")
    controller.settings.setValue("anki_context_content", "both")
    controller.settings.setValue("anki_duplicate_policy", "allow")
    controller.cfg.context_lines = 2
    controller._context = ["one", "two", "three", "current"]

    controller.sendLineToAnki("current", "translation")

    req_id, payload = requests[-1]
    assert req_id == controller._anki_req_id
    assert payload["deck"] == "Game"
    assert payload["model"] == "Sentence"
    assert payload["front_field"] == "Expression"
    assert payload["back_field"] == "Meaning"
    assert payload["tags"] == ["jp", "game"]
    assert payload["extra_fields"] == {"Context": "two\nthree\ncurrent"}
    assert payload["allow_duplicate"] is True
    assert payload["duplicate_scope"] == "deck"
    # Draft edits never save settings behind the user's back.
    assert controller.cfg.anki_deck == "Default"
    assert controller.cfg.anki_model == "Basic"


def test_controller_send_uses_live_cfg_when_settings_not_dirty(controller):
    controller.ankiSendRequested.disconnect()
    requests: list[tuple] = []
    controller.ankiSendRequested.connect(lambda *args: requests.append(args))
    controller.cfg.anki_deck = "SavedDeck"
    controller.cfg.anki_model = "SavedModel"
    controller.cfg.anki_tags = ["saved"]
    controller.sendLineToAnki("front", "back")
    payload = requests[-1][1]
    assert payload["deck"] == "SavedDeck"
    assert payload["model"] == "SavedModel"
    assert payload["tags"] == ["saved"]


def test_controller_context_modes_and_disabled_context(controller):
    controller.ankiSendRequested.disconnect()
    requests: list[tuple] = []
    controller.ankiSendRequested.connect(lambda *args: requests.append(args))
    controller._context = ["before"]
    controller.settings.setValue("anki_context_enabled", True)
    controller.settings.setValue("anki_context_content", "sentence")
    controller.sendLineToAnki("line", "translation")
    assert requests[-1][1]["extra_fields"] == {"Context": "line"}

    controller.settings.setValue("anki_context_content", "context")
    controller.sendLineToAnki("line", "translation")
    assert requests[-1][1]["extra_fields"] == {"Context": "before"}

    controller.settings.setValue("anki_context_enabled", False)
    controller.settings.setValue("anki_context_content", "both")
    controller.sendLineToAnki("line", "translation")
    assert requests[-1][1]["extra_fields"] == {}


def test_controller_anki_result_toast_stale_and_pause_guards(controller):
    controller.ankiSendRequested.disconnect()
    requests: list[tuple] = []
    controller.ankiSendRequested.connect(lambda *args: requests.append(args))
    toasts: list[str] = []
    controller.toastRequested.connect(toasts.append)

    controller.sendLineToAnki("", "translation")
    assert toasts == ["Nothing to send yet"]
    assert requests == []

    controller.sendLineToAnki("front", "back")
    req_id, payload = requests[-1]
    assert payload["allow_duplicate"] is False  # default duplicate policy
    controller._on_anki_result(req_id - 1, False, "stale failure")
    assert "stale failure" not in toasts

    controller._on_anki_result(req_id, False, "AnkiConnect error: duplicate — set Allow")
    assert toasts[-1] == "AnkiConnect error: duplicate — set Allow"

    controller.pause()
    controller._on_anki_result(req_id, True, "Sent to Anki")
    assert "Sent to Anki" not in toasts


def test_controller_test_action_request_status_stale_and_pause(controller):
    controller.ankiTestRequested.disconnect()
    requests: list[tuple] = []
    controller.ankiTestRequested.connect(lambda *args: requests.append(args))
    toasts: list[str] = []
    controller.toastRequested.connect(toasts.append)
    changes: list[bool] = []
    controller.stateChanged.connect(lambda: changes.append(True))

    controller.settings.setValue("anki_host", "http://draft:8765")
    controller.settings.setValue("anki_deck", "Game")
    controller.settings.setValue("anki_model", "Sentence")
    controller.settings.setValue("anki_front_field", "Expression")
    controller.settings.setValue("anki_back_field", "Meaning")
    controller.settings.setValue("anki_context_enabled", True)
    controller.settings.setValue("anki_context_field", "Context")

    controller.testAnkiConnection()
    req_id, payload = requests[-1]
    assert payload == {
        "host": "http://draft:8765",
        "deck": "Game",
        "model": "Sentence",
        "front_field": "Expression",
        "back_field": "Meaning",
        "extra_fields": ["Context"],
    }
    assert controller.ankiTestBusy is True
    assert controller.ankiTestOk is False
    assert "Testing" in controller.ankiTestStatus
    assert changes

    # Old/stale request results are dropped while a request is in flight.
    controller._on_anki_test_result(req_id - 1, True, "stale ok")
    assert controller.ankiTestBusy is True
    assert "stale" not in controller.ankiTestStatus
    assert toasts == []

    # A newer request supersedes the old one; its stale result is ignored.
    controller.testAnki()
    new_id, _payload = requests[-1]
    assert new_id > req_id
    controller._on_anki_test_result(req_id, True, "old ok")
    assert controller.ankiTestBusy is True
    controller._on_anki_test_result(new_id, True, "AnkiConnect 6 reachable")
    assert controller.ankiTestBusy is False
    assert controller.ankiTestOk is True
    assert controller.ankiTestStatus == "AnkiConnect 6 reachable"
    assert toasts[-1] == "AnkiConnect 6 reachable"

    controller.testAnki()
    busy_id, _payload = requests[-1]
    controller.pause()
    assert controller.ankiTestBusy is False
    assert controller.ankiTestStatus == ""
    controller._on_anki_test_result(busy_id, False, "late failure")
    assert "late" not in controller.ankiTestStatus
    assert "late failure" not in toasts


def test_controller_save_settings_persists_anki_fields(controller):
    from crescent.config import AppConfig

    controller.settings.setValue("anki_deck", "Game")
    controller.settings.setValue("anki_model", "Sentence")
    controller.settings.setValue("anki_front_field", "Expression")
    controller.settings.setValue("anki_back_field", "Meaning")
    controller.settings.setValue("anki_tags", ["jp", "game"])
    controller.settings.setValue("anki_context_enabled", True)
    controller.settings.setValue("anki_context_field", "Notes")
    controller.settings.setValue("anki_context_content", "sentence")
    controller.settings.setValue("anki_duplicate_policy", "allow")
    controller.saveSettings()
    loaded = AppConfig.load()
    assert loaded.anki_deck == "Game"
    assert loaded.anki_model == "Sentence"
    assert loaded.anki_front_field == "Expression"
    assert loaded.anki_back_field == "Meaning"
    assert loaded.anki_tags == ["jp", "game"]
    assert loaded.anki_context_enabled is True
    assert loaded.anki_context_field == "Notes"
    assert loaded.anki_context_content == "sentence"
    assert loaded.anki_duplicate_policy == "allow"


def test_controller_shutdown_drops_anki_results(controller):
    controller.ankiSendRequested.disconnect()
    controller.ankiTestRequested.disconnect()
    toasts: list[str] = []
    controller.toastRequested.connect(toasts.append)
    controller._anki_req_id = 5
    controller._anki_test_req_id = 9
    controller._anki_test_busy = True
    controller.shutdown()
    controller._on_anki_result(5, True, "late note")
    controller._on_anki_test_result(9, True, "late test")
    assert toasts == []
    assert controller.ankiTestBusy is False
