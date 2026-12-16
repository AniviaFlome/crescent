"""AnkiConnect request helpers for the background worker."""
from __future__ import annotations


def send_anki(payload) -> tuple[bool, str]:
    """Send one note to AnkiConnect off the GUI thread."""
    try:
        from ...anki.connect import add_note
        data = dict(payload or {})
        tags = data.get("tags") if "tags" in data else None
        if isinstance(tags, str):
            tags = [s.strip() for s in tags.split(",") if s.strip()]
        elif tags is not None:
            tags = [str(t) for t in tags]
        extra_fields = data.get("extra_fields")
        allow_duplicate = data.get("allow_duplicate")
        if allow_duplicate is None and data.get("duplicate_policy"):
            allow_duplicate = (
                str(data.get("duplicate_policy")).strip().lower() == "allow")
        duplicate_scope = data.get("duplicate_scope")
        if not duplicate_scope and allow_duplicate is not None:
            duplicate_scope = "deck"
        add_note(
            deck=str(data.get("deck") or "Default"),
            model=str(data.get("model") or "Basic"),
            front=str(data.get("front") or ""),
            back=str(data.get("back") or ""),
            tags=tags,
            host=str(data.get("host") or "http://127.0.0.1:8765"),
            front_field=str(data.get("front_field") or "Front"),
            back_field=str(data.get("back_field") or "Back"),
            extra_fields=(extra_fields
                          if isinstance(extra_fields, dict) else None),
            allow_duplicate=(bool(allow_duplicate)
                             if allow_duplicate is not None else None),
            duplicate_scope=(str(duplicate_scope)
                             if duplicate_scope else None),
            timeout=float(data.get("timeout") or 10.0),
        )
        return True, "Sent to Anki"
    except Exception as e:
        message = str(e) or "Anki failed"
        if "anki" not in message.lower():
            message = f"Anki failed: {message}"
        return False, message


def test_anki(payload) -> tuple[bool, str]:
    """Test AnkiConnect connectivity, deck, note type, and fields."""
    try:
        from ...anki.connect import test_connection
        data = dict(payload or {})
        extra_fields = data.get("extra_fields")
        result = test_connection(
            host=str(data.get("host") or "http://127.0.0.1:8765"),
            deck=str(data.get("deck") or ""),
            model=str(data.get("model") or ""),
            front_field=str(data.get("front_field") or "Front"),
            back_field=str(data.get("back_field") or "Back"),
            extra_fields=extra_fields,
            timeout=float(data.get("timeout") or 10.0),
        )
        message = str((result or {}).get("message")
                      or "Anki connection OK")
        return True, message
    except Exception as e:
        message = str(e) or "Anki connection test failed"
        if "anki" not in message.lower():
            message = f"Anki test failed: {message}"
        return False, message
