"""Qt-free Anki send/test state machine for the UI controller."""
from __future__ import annotations

from ..config import (
    _canon_anki_context_content,
    _canon_anki_duplicate_policy,
    _normalize_anki_tags,
)
from ..i18n import tr


class AnkiState:
    """Owns Anki send/test request state, payloads, and transitions.

    The UI controller injects plain callables for settings, context, signals,
    and shutdown checks so this module stays independent of Qt and UI code.
    """

    def __init__(
        self,
        *,
        get_setting,
        last_pair,
        get_context,
        get_context_limit,
        is_shutdown,
        emit_send,
        emit_test,
        state_changed,
        toast,
    ) -> None:
        self._get_setting = get_setting
        self._last_pair = last_pair
        self._get_context = get_context
        self._get_context_limit = get_context_limit
        self._is_shutdown = is_shutdown
        self._emit_send = emit_send
        self._emit_test = emit_test
        self._state_changed = state_changed
        self._toast = toast

        self.send_req_id = 0
        self.test_req_id = 0
        self.test_busy = False
        self.test_ok = False
        self.test_status = ""
        self.send_busy = False
        self.send_ok = False
        self.send_status = ""

    # -- settings / payloads ---------------------------------------------
    def setting(self, key: str, default=None):
        return self._get_setting(key, default)

    def common_payload(self) -> dict:
        host = (str(self.setting(
            "anki_host", "http://127.0.0.1:8765") or "").strip()
            or "http://127.0.0.1:8765")
        deck = (str(self.setting("anki_deck", "Default") or "").strip()
                or "Default")
        model = (str(self.setting("anki_model", "Basic") or "").strip()
                 or "Basic")
        front_field = (str(self.setting(
            "anki_front_field", "Front") or "").strip() or "Front")
        back_field = (str(self.setting(
            "anki_back_field", "Back") or "").strip() or "Back")
        context_enabled = bool(self.setting("anki_context_enabled", False))
        context_field = (str(self.setting(
            "anki_context_field", "Context") or "").strip() or "Context")
        context_content = _canon_anki_context_content(
            self.setting("anki_context_content", "both"))
        duplicate_policy = _canon_anki_duplicate_policy(
            self.setting("anki_duplicate_policy", "prevent"))
        tags = _normalize_anki_tags(
            self.setting("anki_tags", ["crescent"]))
        return {
            "host": host,
            "deck": deck,
            "model": model,
            "front_field": front_field,
            "back_field": back_field,
            "tags": tags,
            "context_enabled": context_enabled,
            "context_field": context_field,
            "context_content": context_content,
            "duplicate_policy": duplicate_policy,
        }

    def context_lines(self, front: str) -> list[str]:
        lines = [str(item or "").strip()
                 for item in list(self._get_context() or [])]
        lines = [line for line in lines if line]
        clean_front = (front or "").strip()
        if lines and clean_front and lines[-1] == clean_front:
            lines = lines[:-1]
        try:
            limit = max(0, int(self._get_context_limit() or 0))
        except (TypeError, ValueError):
            limit = 5
        if limit <= 0:
            return []
        return lines[-limit:]

    def context_text(self, front: str, content: str) -> str:
        sentence = (front or "").strip()
        if content == "sentence":
            return sentence
        context = "\n".join(self.context_lines(sentence))
        if content == "context":
            return context
        parts = []
        if context:
            parts.append(context)
        if sentence:
            parts.append(sentence)
        return "\n".join(parts)

    def test_payload(self) -> dict:
        common = self.common_payload()
        extra_fields = ([common["context_field"]]
                        if common["context_enabled"] else [])
        return {
            "host": common["host"],
            "deck": common["deck"],
            "model": common["model"],
            "front_field": common["front_field"],
            "back_field": common["back_field"],
            "extra_fields": extra_fields,
        }

    # -- send ------------------------------------------------------------
    def send_current(self) -> None:
        src, dst = self._last_pair()
        self.send_line(src, dst)

    def send_line(self, front: str, back: str) -> None:
        if self._is_shutdown():
            return
        front = (front or "").strip()
        back = (back or "").strip()
        if not front or not back:
            self.send_busy = False
            self.send_ok = False
            self.send_status = tr("Nothing to send yet", 'AppController')
            self._toast(tr("Nothing to send yet", 'AppController'))
            self._state_changed()
            return
        common = self.common_payload()
        extra_fields: dict[str, str] = {}
        if common["context_enabled"]:
            text = self.context_text(front, str(common["context_content"]))
            if text:
                extra_fields[str(common["context_field"])] = text
        self.send_req_id += 1
        self.send_busy = True
        self.send_ok = False
        self.send_status = tr("Sending to Anki…", 'AppController')
        self._state_changed()
        self._emit_send(self.send_req_id, {
            "deck": common["deck"],
            "host": common["host"],
            "front": front,
            "back": back,
            "model": common["model"],
            "front_field": common["front_field"],
            "back_field": common["back_field"],
            "tags": list(common["tags"]),
            "extra_fields": extra_fields,
            "allow_duplicate": common["duplicate_policy"] == "allow",
            "duplicate_scope": "deck",
        })

    def on_send_result(self, req_id: int, ok: bool, message: str) -> None:
        if self._is_shutdown() or req_id != self.send_req_id:
            return
        self.send_busy = False
        self.send_ok = bool(ok)
        self.send_status = str(message or (
            tr("Sent to Anki", 'AppController') if ok
            else tr("Anki request failed", 'AppController')))
        self._toast(self.send_status)
        self._state_changed()

    # -- connection test -------------------------------------------------
    def test_connection(self) -> None:
        if self._is_shutdown():
            return
        self.test_req_id += 1
        self.test_busy = True
        self.test_ok = False
        self.test_status = tr(
            "Testing AnkiConnect and note type…", 'AppController')
        self._state_changed()
        self._emit_test(self.test_req_id, self.test_payload())

    def on_test_result(self, req_id: int, ok: bool, message: str) -> None:
        if self._is_shutdown() or req_id != self.test_req_id:
            return
        self.test_busy = False
        self.test_ok = bool(ok)
        self.test_status = str(message or (
            tr("Anki connection OK", 'AppController') if ok
            else tr("Anki connection test failed", 'AppController')))
        self._toast(self.test_status)
        self._state_changed()

    # -- resets ----------------------------------------------------------
    def _clear_test(self) -> None:
        self.test_busy = False
        self.test_ok = False
        self.test_status = ""

    def _clear_send(self) -> None:
        self.send_busy = False
        self.send_ok = False
        self.send_status = ""

    def reset_for_shutdown(self) -> None:
        self.send_req_id += 1
        self.test_req_id += 1
        self._clear_test()
        self._clear_send()

    def reset_on_pause_inactive(self) -> bool:
        """Invalidate in-flight requests and clear busy/status if present.

        Emits ``state_changed`` only when one of the status triples changed
        and returns whether that happened, so the controller can combine it
        with its own reset in a single notification.
        """
        self.send_req_id += 1
        self.test_req_id += 1
        changed = False
        if self.test_busy or self.test_status:
            self._clear_test()
            changed = True
        if self.send_busy or self.send_status:
            self._clear_send()
            changed = True
        if changed:
            self._state_changed()
        return changed

    def reset_on_pause_active(self) -> None:
        self.send_req_id += 1
        self.test_req_id += 1
        self._clear_test()
        self._clear_send()
