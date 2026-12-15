"""AnkiConnect client (Anki must run with AnkiConnect add-on). Stdlib urllib."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable, Mapping

DEFAULT_HOST = "http://127.0.0.1:8765"
DEFAULT_DECK = "Default"
DEFAULT_MODEL = "Basic"
DEFAULT_FRONT_FIELD = "Front"
DEFAULT_BACK_FIELD = "Back"
DEFAULT_TAGS = ("crescent",)
ANKICONNECT_HINT = (
    "Start Anki and install/enable the AnkiConnect add-on (code 2055492159)."
)


class AnkiConnectError(RuntimeError):
    """AnkiConnect/transport failure with an actionable message."""


def _actionable_error(error, *, action: str = "", params: dict | None = None) -> str:
    err = str(error or "").strip() or "unknown error"
    low = err.lower()
    note = {}
    if isinstance(params, dict) and isinstance(params.get("note"), dict):
        note = params["note"]
    deck = str(note.get("deckName") or "")
    model = str(note.get("modelName") or "")
    hints: list[str] = []
    if "duplicate" in low or "already exists" in low:
        where = f" in deck '{deck}'" if deck else ""
        hints.append(
            f"This note already exists{where}. Change the deck or front text, "
            "or set Duplicate policy to 'Allow' in Settings → General → Anki."
        )
    elif "deck" in low and any(
            token in low for token in ("not found", "missing", "does not exist",
                                       "doesn't exist")):
        target = f"'{deck}'" if deck else "the configured deck"
        hints.append(
            f"Deck {target} was not found. Create it in Anki or choose an "
            "existing deck in Settings → General → Anki."
        )
    elif ("model" in low or "note type" in low) and any(
            token in low for token in ("not found", "missing", "does not exist",
                                       "doesn't exist")):
        target = f"'{model}'" if model else "the configured note type"
        hints.append(
            f"Note type {target} was not found. Match Anki's note type name in "
            "Settings → General → Anki."
        )
    elif "field" in low and any(
            token in low for token in ("not found", "missing", "does not exist",
                                       "doesn't exist", "invalid")):
        hints.append(
            "Check the Front/Back/extra field names in Settings → General → "
            "Anki against the note type's fields."
        )
    elif "connection" in low or "refused" in low or "timed out" in low:
        hints.append(ANKICONNECT_HINT)
    else:
        hints.append(ANKICONNECT_HINT)
    return f"AnkiConnect error: {err} — {' '.join(hints)}"


def invoke(action: str, params: dict | None = None,
           host: str = DEFAULT_HOST, version: int = 6,
           timeout: float = 10.0):
    clean_host = str(host or "").strip()
    parsed = urllib.parse.urlparse(clean_host)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"invalid AnkiConnect host URL (must be http:// or https://): {host!r}")
    payload = {"action": action, "version": version, "params": params or {}}
    body = json.dumps(payload).encode()
    req = urllib.request.Request(clean_host, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as exc:
        raise AnkiConnectError(
            f"AnkiConnect HTTP {exc.code} at {clean_host} — check that the URL "
            f"points to Anki. {ANKICONNECT_HINT}") from exc
    except TimeoutError as exc:
        raise AnkiConnectError(
            f"Timed out connecting to AnkiConnect at {clean_host}. Check the "
            "host/port in Settings → General → Anki and that Anki is responsive."
        ) from exc
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, TimeoutError):
            raise AnkiConnectError(
                f"Timed out connecting to AnkiConnect at {clean_host}. Check "
                "the host/port in Settings → General → Anki and that Anki is "
                "responsive.") from exc
        if isinstance(reason, ConnectionRefusedError) or "refused" in str(reason).lower():
            raise AnkiConnectError(
                f"Could not connect to AnkiConnect at {clean_host}: connection "
                f"refused. {ANKICONNECT_HINT} Also check the host/port in "
                "Settings → General → Anki.") from exc
        raise AnkiConnectError(
            f"Could not reach AnkiConnect at {clean_host}: {reason}. "
            f"{ANKICONNECT_HINT}") from exc
    except ConnectionRefusedError as exc:
        raise AnkiConnectError(
            f"Could not connect to AnkiConnect at {clean_host}: connection "
            f"refused. {ANKICONNECT_HINT} Also check the host/port in "
            "Settings → General → Anki.") from exc
    except OSError as exc:
        raise AnkiConnectError(
            f"Could not reach AnkiConnect at {clean_host}: {exc}. "
            f"{ANKICONNECT_HINT}") from exc
    try:
        out = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise AnkiConnectError(
            f"Invalid response from AnkiConnect at {clean_host} — check that "
            "this URL points to AnkiConnect, not another service.") from exc
    # AnkiConnect reports failures as HTTP 200 + {"error": "..."}: surface
    # them instead of letting callers treat a dropped note as success.
    if isinstance(out, dict) and out.get("error"):
        raise AnkiConnectError(
            _actionable_error(out["error"], action=action, params=params))
    return out


def version(host: str = DEFAULT_HOST, timeout: float = 10.0) -> int:
    """Return the AnkiConnect API version (also validates connectivity)."""
    out = invoke("version", host=host, timeout=timeout)
    return int(out.get("result"))


def deckNames(host: str = DEFAULT_HOST, timeout: float = 10.0) -> list[str]:
    out = invoke("deckNames", host=host, timeout=timeout)
    return [str(name) for name in (out.get("result") or [])]


def modelNames(host: str = DEFAULT_HOST, timeout: float = 10.0) -> list[str]:
    out = invoke("modelNames", host=host, timeout=timeout)
    return [str(name) for name in (out.get("result") or [])]


def modelFieldNames(model: str, host: str = DEFAULT_HOST,
                    timeout: float = 10.0) -> list[str]:
    out = invoke("modelFieldNames", {"modelName": str(model)},
                 host=host, timeout=timeout)
    return [str(name) for name in (out.get("result") or [])]


# Snake-case aliases for callers/tests that prefer Python naming.
deck_names = deckNames
model_names = modelNames
model_field_names = modelFieldNames


def _extra_field_names(extra_fields) -> list[str]:
    if isinstance(extra_fields, Mapping):
        raw = list(extra_fields.keys())
    elif isinstance(extra_fields, (str, bytes)):
        raw = [extra_fields]
    elif isinstance(extra_fields, Iterable):
        raw = list(extra_fields)
    else:
        raw = []
    out: list[str] = []
    for name in raw:
        clean = str(name or "").strip()
        if clean and clean not in out:
            out.append(clean)
    return out


def _find_name(names: list[str], wanted: str) -> str | None:
    if wanted in names:
        return wanted
    low = wanted.casefold()
    for name in names:
        if name.casefold() == low:
            return name
    return None


def test_connection(host: str = DEFAULT_HOST, deck: str = "",
                    model: str = "",
                    front_field: str = DEFAULT_FRONT_FIELD,
                    back_field: str = DEFAULT_BACK_FIELD,
                    extra_fields=None,
                    timeout: float = 10.0) -> dict:
    """Verify AnkiConnect reachability, deck, note type, and field names.

    Returns a structured summary with a user-facing ``message`` on success.
    Raises ``AnkiConnectError`` with actionable guidance on any mismatch.
    """
    clean_host = str(host or "").strip() or DEFAULT_HOST
    api_version = version(host=clean_host, timeout=timeout)
    wanted_deck = str(deck or "").strip()
    decks = (deckNames(host=clean_host, timeout=timeout)
             if wanted_deck else [])
    actual_deck = ""
    if wanted_deck:
        actual_deck = _find_name(decks, wanted_deck) or ""
        if not actual_deck:
            available = ", ".join(decks[:12]) or "(none)"
            raise AnkiConnectError(
                f"AnkiConnect {api_version} is reachable, but deck "
                f"'{wanted_deck}' was not found. Available decks: {available}. "
                "Create it in Anki or choose an existing deck in Settings → "
                "General → Anki.")
    wanted_model = str(model or "").strip()
    models = (modelNames(host=clean_host, timeout=timeout)
              if wanted_model else [])
    actual_model = ""
    fields: list[str] = []
    if wanted_model:
        actual_model = _find_name(models, wanted_model) or ""
        if not actual_model:
            available = ", ".join(models[:12]) or "(none)"
            raise AnkiConnectError(
                f"AnkiConnect {api_version} is reachable, but note type "
                f"'{wanted_model}' was not found. Available note types: "
                f"{available}. Match Anki's note type name in Settings → "
                "General → Anki.")
        fields = modelFieldNames(actual_model, host=clean_host, timeout=timeout)
        wanted_fields: list[str] = []
        for field_name in (
                str(front_field or DEFAULT_FRONT_FIELD).strip(),
                str(back_field or DEFAULT_BACK_FIELD).strip()):
            if field_name and field_name not in wanted_fields:
                wanted_fields.append(field_name)
        for field_name in _extra_field_names(extra_fields):
            if field_name not in wanted_fields:
                wanted_fields.append(field_name)
        missing = [name for name in wanted_fields
                   if _find_name(fields, name) is None]
        if missing:
            available = ", ".join(fields) or "(none)"
            raise AnkiConnectError(
                f"Note type '{actual_model}' is missing field(s): "
                f"{', '.join(missing)}. Available fields: {available}. Update "
                "the field names in Settings → General → Anki or add the "
                "fields in Anki.")
    parts = [f"AnkiConnect {api_version} reachable"]
    if actual_deck:
        parts.append(f"deck '{actual_deck}'")
    if actual_model:
        parts.append(f"note type '{actual_model}' ({', '.join(fields)})")
    return {
        "ok": True,
        "version": api_version,
        "deck": actual_deck,
        "model": actual_model,
        "fields": fields,
        "decks": decks,
        "models": models,
        "message": " · ".join(parts),
    }


check_connection = test_connection


def add_note(deck: str = DEFAULT_DECK, model: str = DEFAULT_MODEL,
             front: str = "", back: str = "", tags: list[str] | None = None,
             host: str = DEFAULT_HOST, *,
             front_field: str = DEFAULT_FRONT_FIELD,
             back_field: str = DEFAULT_BACK_FIELD,
             extra_fields: dict | None = None,
             allow_duplicate: bool | None = None,
             duplicate_scope: str | None = None,
             timeout: float = 10.0) -> dict:
    deck_name = str(deck or "").strip() or DEFAULT_DECK
    model_name = str(model or "").strip() or DEFAULT_MODEL
    front_name = str(front_field or "").strip() or DEFAULT_FRONT_FIELD
    back_name = str(back_field or "").strip() or DEFAULT_BACK_FIELD
    if front_name.casefold() == back_name.casefold():
        raise ValueError("Anki front and back field names must be different")
    fields: dict[str, str] = {
        front_name: str(front or ""),
        back_name: str(back or ""),
    }
    if isinstance(extra_fields, Mapping):
        for raw_name, raw_value in extra_fields.items():
            name = str(raw_name or "").strip()
            if not name or raw_value is None:
                continue
            if name.casefold() in (front_name.casefold(), back_name.casefold()):
                continue
            fields[name] = str(raw_value)
    if tags is None:
        resolved_tags = list(DEFAULT_TAGS)
    else:
        resolved_tags = []
        for tag in tags:
            clean = str(tag or "").strip()
            if clean and clean not in resolved_tags:
                resolved_tags.append(clean)
    note = {
        "deckName": deck_name,
        "modelName": model_name,
        "fields": fields,
        "tags": resolved_tags,
    }
    params: dict = {"note": note}
    options: dict = {}
    if allow_duplicate is not None:
        options["allowDuplicate"] = bool(allow_duplicate)
        if duplicate_scope:
            options["duplicateScope"] = str(duplicate_scope)
    elif duplicate_scope:
        options["duplicateScope"] = str(duplicate_scope)
    if options:
        params["options"] = options
    return invoke("addNote", params, host=host, timeout=timeout)
