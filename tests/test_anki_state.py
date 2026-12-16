"""Qt-free Anki send/test state machine tests."""
from __future__ import annotations

import pytest

from crescent.anki.state import AnkiState


class _Fakes:
    def __init__(self) -> None:
        self.settings = {
            "anki_host": "http://127.0.0.1:8765",
            "anki_deck": "Default",
            "anki_model": "Basic",
            "anki_front_field": "Front",
            "anki_back_field": "Back",
            "anki_context_enabled": False,
            "anki_context_field": "Context",
            "anki_context_content": "both",
            "anki_duplicate_policy": "prevent",
            "anki_tags": ["crescent"],
        }
        self.pair = ("", "")
        self.context: list[str] = []
        self.context_limit = 5
        self.shutdown = False
        self.events: list = []
        self.sends: list[tuple] = []
        self.tests: list[tuple] = []
        self.toasts: list[str] = []


@pytest.fixture
def anki():
    f = _Fakes()

    def emit_send(req_id, payload):
        f.sends.append((req_id, payload))
        f.events.append(("send", req_id))

    def emit_test(req_id, payload):
        f.tests.append((req_id, payload))
        f.events.append(("test", req_id))

    def toast(text):
        f.toasts.append(text)
        f.events.append(("toast", text))

    f.state = AnkiState(
        get_setting=lambda key, default=None: f.settings.get(key, default),
        last_pair=lambda: f.pair,
        get_context=lambda: f.context,
        get_context_limit=lambda: f.context_limit,
        is_shutdown=lambda: f.shutdown,
        emit_send=emit_send,
        emit_test=emit_test,
        state_changed=lambda: f.events.append("state_changed"),
        toast=toast,
    )
    return f


def test_settings_and_common_payload_defaults_overrides():
    seen: list[tuple] = []

    def get_setting(key, default=None):
        seen.append((key, default))
        return {
            "anki_host": "  ",
            "anki_deck": " Game ",
            "anki_model": "",
            "anki_front_field": "Expression",
            "anki_back_field": " ",
            "anki_context_enabled": True,
            "anki_context_field": "Notes",
            "anki_context_content": "all",
            "anki_duplicate_policy": "allow_duplicates",
            "anki_tags": " jp, game, JP, ",
        }[key]

    state = AnkiState(
        get_setting=get_setting,
        last_pair=lambda: ("", ""),
        get_context=list,
        get_context_limit=lambda: 5,
        is_shutdown=lambda: False,
        emit_send=lambda *a: None,
        emit_test=lambda *a: None,
        state_changed=lambda: None,
        toast=lambda *a: None,
    )
    assert state.setting("anki_deck", "Fallback") == " Game "
    assert state.common_payload() == {
        "host": "http://127.0.0.1:8765",
        "deck": "Game",
        "model": "Basic",
        "front_field": "Expression",
        "back_field": "Back",
        "tags": ["jp", "game"],
        "context_enabled": True,
        "context_field": "Notes",
        "context_content": "both",
        "duplicate_policy": "allow",
    }
    assert state.test_payload() == {
        "host": "http://127.0.0.1:8765",
        "deck": "Game",
        "model": "Basic",
        "front_field": "Expression",
        "back_field": "Back",
        "extra_fields": ["Notes"],
    }
    assert seen


def test_context_lines_modes_limit_and_fallback(anki):
    state = anki.state
    anki.context = [" one ", "", "two", "three", "current"]
    anki.context_limit = 2
    assert state.context_lines("current") == ["two", "three"]
    assert state.context_lines("other") == ["three", "current"]
    assert state.context_text("current", "sentence") == "current"
    assert state.context_text("current", "context") == "two\nthree"
    assert state.context_text("current", "both") == "two\nthree\ncurrent"

    anki.context_limit = 0
    assert state.context_lines("current") == []
    anki.context_limit = "bad"
    assert state.context_lines("current") == ["one", "two", "three"]


def test_send_current_builds_payload_and_transitions(anki):
    state = anki.state
    anki.settings.update({
        "anki_host": " http://draft:8765 ",
        "anki_deck": "Game",
        "anki_model": "Sentence",
        "anki_front_field": "Expression",
        "anki_back_field": "Meaning",
        "anki_context_enabled": True,
        "anki_context_field": "Notes",
        "anki_context_content": "both",
        "anki_duplicate_policy": "allow",
        "anki_tags": ["jp", "game"],
    })
    anki.pair = (" current ", "translation")
    anki.context = ["one", "two", "three", "current"]
    anki.context_limit = 2

    state.send_current()

    assert len(anki.sends) == 1
    req_id, payload = anki.sends[0]
    assert req_id == 1 == state.send_req_id
    assert payload == {
        "deck": "Game",
        "host": "http://draft:8765",
        "front": "current",
        "back": "translation",
        "model": "Sentence",
        "front_field": "Expression",
        "back_field": "Meaning",
        "tags": ["jp", "game"],
        "extra_fields": {"Notes": "two\nthree\ncurrent"},
        "allow_duplicate": True,
        "duplicate_scope": "deck",
    }
    assert state.send_busy is True
    assert state.send_ok is False
    assert state.send_status == "Sending to Anki…"
    assert anki.events == ["state_changed", ("send", 1)]
    assert anki.toasts == []

    anki.settings["anki_context_enabled"] = False
    state.send_line("front", "back")
    assert state.send_req_id == 2
    assert anki.sends[-1][0] == 2
    assert anki.sends[-1][1]["extra_fields"] == {}


def test_send_empty_clears_state_without_increment(anki):
    state = anki.state
    state.send_req_id = 4
    state.send_busy = True
    state.send_ok = True
    state.send_status = "old"

    state.send_line("   ", "translation")

    assert state.send_req_id == 4
    assert state.send_busy is False
    assert state.send_ok is False
    assert state.send_status == "Nothing to send yet"
    assert anki.sends == []
    assert anki.toasts == ["Nothing to send yet"]
    assert anki.events == [
        ("toast", "Nothing to send yet"),
        "state_changed",
    ]


def test_send_result_stale_shutdown_and_defaults(anki):
    state = anki.state
    state.send_line("front", "back")
    anki.events.clear()
    anki.toasts.clear()

    state.on_send_result(0, True, "stale")
    assert state.send_busy is True
    assert state.send_status == "Sending to Anki…"
    assert anki.events == []
    assert anki.toasts == []

    state.on_send_result(1, True, "")
    assert state.send_busy is False
    assert state.send_ok is True
    assert state.send_status == "Sent to Anki"
    assert anki.events == [
        ("toast", "Sent to Anki"),
        "state_changed",
    ]

    state.send_line("front", "back")
    state.on_send_result(2, False, "")
    assert state.send_busy is False
    assert state.send_ok is False
    assert state.send_status == "Anki request failed"
    assert anki.toasts[-1] == "Anki request failed"

    state.send_line("front", "back")
    state.on_send_result(3, False, "AnkiConnect error: duplicate")
    assert state.send_status == "AnkiConnect error: duplicate"

    anki.events.clear()
    anki.toasts.clear()
    anki.shutdown = True
    state.send_line("new", "line")
    state.on_send_result(3, True, "late")
    assert state.send_status == "AnkiConnect error: duplicate"
    assert anki.events == []
    assert anki.toasts == []


def test_test_connection_flow_payload_and_results(anki):
    state = anki.state
    anki.settings.update({
        "anki_host": "http://draft:8765",
        "anki_deck": "Game",
        "anki_model": "Sentence",
        "anki_front_field": "Expression",
        "anki_back_field": "Meaning",
        "anki_context_enabled": True,
        "anki_context_field": "Context",
    })

    state.test_connection()
    assert len(anki.tests) == 1
    req_id, payload = anki.tests[0]
    assert req_id == 1 == state.test_req_id
    assert payload == {
        "host": "http://draft:8765",
        "deck": "Game",
        "model": "Sentence",
        "front_field": "Expression",
        "back_field": "Meaning",
        "extra_fields": ["Context"],
    }
    assert state.test_busy is True
    assert state.test_ok is False
    assert state.test_status == "Testing AnkiConnect and note type…"
    assert anki.events == ["state_changed", ("test", 1)]

    anki.events.clear()
    state.on_test_result(0, True, "stale")
    assert state.test_busy is True
    assert anki.events == []

    state.on_test_result(1, True, "")
    assert state.test_busy is False
    assert state.test_ok is True
    assert state.test_status == "Anki connection OK"
    assert anki.events == [
        ("toast", "Anki connection OK"),
        "state_changed",
    ]

    state.test_connection()
    assert state.test_req_id == 2
    state.on_test_result(2, False, "")
    assert state.test_busy is False
    assert state.test_ok is False
    assert state.test_status == "Anki connection test failed"

    state.test_connection()
    state.on_test_result(3, True, "AnkiConnect 6 reachable")
    assert state.test_status == "AnkiConnect 6 reachable"
    assert anki.toasts[-1] == "AnkiConnect 6 reachable"

    anki.events.clear()
    anki.toasts.clear()
    anki.shutdown = True
    state.test_connection()
    assert len(anki.tests) == 3
    state.on_test_result(3, False, "late")
    assert state.test_status == "AnkiConnect 6 reachable"
    assert anki.events == []
    assert anki.toasts == []


def test_reset_for_shutdown_and_pause_active(anki):
    state = anki.state
    state.send_req_id = 5
    state.test_req_id = 9
    state.send_busy = True
    state.send_ok = True
    state.send_status = "sending"
    state.test_busy = True
    state.test_ok = True
    state.test_status = "testing"

    state.reset_for_shutdown()
    assert (state.send_req_id, state.test_req_id) == (6, 10)
    assert state.send_busy is False
    assert state.send_ok is False
    assert state.send_status == ""
    assert state.test_busy is False
    assert state.test_ok is False
    assert state.test_status == ""
    assert anki.events == []
    assert anki.toasts == []

    state.send_busy = True
    state.send_ok = True
    state.send_status = "sending"
    state.test_busy = True
    state.test_ok = True
    state.test_status = "testing"
    state.reset_on_pause_active()
    assert (state.send_req_id, state.test_req_id) == (7, 11)
    assert state.send_busy is False
    assert state.send_ok is False
    assert state.send_status == ""
    assert state.test_busy is False
    assert state.test_ok is False
    assert state.test_status == ""
    assert anki.events == []
    assert anki.toasts == []


def test_reset_on_pause_inactive_conditional_clearing_and_notification(anki):
    state = anki.state
    state.send_req_id = 5
    state.test_req_id = 9
    state.send_ok = True

    assert state.reset_on_pause_inactive() is False
    assert (state.send_req_id, state.test_req_id) == (6, 10)
    assert state.send_busy is False
    assert state.send_ok is True
    assert state.send_status == ""
    assert anki.events == []

    state.test_busy = True
    state.test_ok = True
    state.test_status = "testing"
    state.send_status = ""
    assert state.reset_on_pause_inactive() is True
    assert (state.send_req_id, state.test_req_id) == (7, 11)
    assert state.test_busy is False
    assert state.test_ok is False
    assert state.test_status == ""
    assert state.send_ok is True
    assert anki.events == ["state_changed"]

    anki.events.clear()
    state.send_busy = True
    state.send_status = "sending"
    state.test_status = "testing"
    assert state.reset_on_pause_inactive() is True
    assert (state.send_req_id, state.test_req_id) == (8, 12)
    assert state.send_busy is False
    assert state.send_ok is False
    assert state.send_status == ""
    assert state.test_busy is False
    assert state.test_ok is False
    assert state.test_status == ""
    assert anki.events == ["state_changed"]
