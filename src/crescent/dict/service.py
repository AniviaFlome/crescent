"""Unified dictionary lookup service.

Selection is language-aware and offline-first:

* Japanese: JMdict/EDICT offline index and imported Yomitan dictionaries are
  queried first; Jisho.org is the online fallback when neither yields rows.
* Other languages: imported Yomitan dictionaries (which may be monolingual or
  bilingual) are tried first; Jisho is only used as an online fallback for
  Japanese/English queries. Unknown languages fail soft to an empty list.

Rows always keep the legacy Jisho keys ``word``, ``reading``, ``meanings`` and
``parts`` and add ``source`` plus tokenizer metadata (``tokens`` and
``furigana``) where available. Duplicate rows are merged and bounded.
"""
from __future__ import annotations

import threading
from pathlib import Path

from .. import languages as _languages
from .. import textutils
from . import jisho, jmdict, tokenizer, yomitan

SOURCE_CHOICES = ("auto", "offline", "jmdict", "yomitan", "jisho")
_SOURCE_ALIASES = {
    "": "auto",
    "auto": "auto",
    "offline": "offline",
    "jmdict": "jmdict",
    "edict": "jmdict",
    "edict2": "jmdict",
    "yomitan": "yomitan",
    "imported": "yomitan",
    "jisho": "jisho",
    "online": "jisho",
    "all": "all",
}
_LANGUAGE_ALIASES = {
    "ja": "Japanese", "jp": "Japanese", "jpn": "Japanese",
    "japanese": "Japanese",
    "en": "English", "eng": "English", "english": "English",
    "zh": "Chinese (Simplified)", "zh-cn": "Chinese (Simplified)",
    "zh-hans": "Chinese (Simplified)", "chs": "Chinese (Simplified)",
    "zh-tw": "Chinese (Traditional)", "zh-hant": "Chinese (Traditional)",
    "cht": "Chinese (Traditional)",
    "ko": "Korean", "kor": "Korean", "korean": "Korean",
    "fr": "French", "fra": "French", "fre": "French", "french": "French",
    "de": "German", "deu": "German", "ger": "German", "german": "German",
    "es": "Spanish", "spa": "Spanish", "spanish": "Spanish",
    "pt": "Portuguese", "por": "Portuguese", "portuguese": "Portuguese",
    "it": "Italian", "ita": "Italian", "italian": "Italian",
    "ru": "Russian", "rus": "Russian", "russian": "Russian",
    "uk": "Ukrainian", "ukr": "Ukrainian", "ukrainian": "Ukrainian",
    "tr": "Turkish", "tur": "Turkish", "turkish": "Turkish",
    "nl": "Dutch", "nld": "Dutch", "dut": "Dutch", "dutch": "Dutch",
    "pl": "Polish", "pol": "Polish", "polish": "Polish",
    "cs": "Czech", "ces": "Czech", "cze": "Czech", "czech": "Czech",
    "sv": "Swedish", "swe": "Swedish", "swedish": "Swedish",
    "da": "Danish", "dan": "Danish", "danish": "Danish",
    "no": "Norwegian", "nor": "Norwegian", "norwegian": "Norwegian",
    "fi": "Finnish", "fin": "Finnish", "finnish": "Finnish",
    "el": "Greek", "ell": "Greek", "gre": "Greek", "greek": "Greek",
    "ar": "Arabic", "ara": "Arabic", "arabic": "Arabic",
    "he": "Hebrew", "heb": "Hebrew", "hebrew": "Hebrew",
    "hi": "Hindi", "hin": "Hindi", "hindi": "Hindi",
    "th": "Thai", "tha": "Thai", "thai": "Thai",
    "vi": "Vietnamese", "vie": "Vietnamese", "vietnamese": "Vietnamese",
    "id": "Indonesian", "ind": "Indonesian", "indonesian": "Indonesian",
    "ro": "Romanian", "ron": "Romanian", "rum": "Romanian",
    "hu": "Hungarian", "hun": "Hungarian", "hungarian": "Hungarian",
    "bg": "Bulgarian", "bul": "Bulgarian", "bulgarian": "Bulgarian",
}
_NAME_BY_LOWER = {name.casefold(): name for name in _languages.LANGUAGES}

try:
    for _provider in ("google", "bing", "libre", "lingva", "mymemory",
                      "deepl", "ocrspace", "tesseract", "argos"):
        for _name, _code in _languages.codes_for(_provider).items():
            if _code:
                _LANGUAGE_ALIASES.setdefault(_code.casefold(), _name)
                _LANGUAGE_ALIASES.setdefault(_code.casefold().split("-")[0],
                                             _name)
except Exception:
    pass


def normalize_source(source: str | None) -> str:
    low = str(source or "").strip().lower()
    return _SOURCE_ALIASES.get(low, "auto")


def normalize_language(language: str | None) -> str:
    raw = str(language or "").strip()
    if not raw:
        return ""
    low = raw.casefold()
    if low in ("auto", "detect"):
        return ""
    if raw in _languages.LANGUAGE_SET:
        return raw
    if low in _NAME_BY_LOWER:
        return _NAME_BY_LOWER[low]
    return _LANGUAGE_ALIASES.get(low, raw)


def resolve_language(language: str | None, query: str = "") -> str:
    canonical = normalize_language(language)
    if canonical:
        return canonical
    guess = ""
    try:
        guess = textutils.guess_source_lang(
            str(query or ""), default_cjk="Japanese")
    except Exception:
        guess = ""
    return normalize_language(guess) or "Japanese"


def _is_japanese(language: str) -> bool:
    low = str(language or "").casefold()
    return low in ("japanese", "ja", "jp", "jpn") or low.startswith("japanese")


def _online_language(language: str) -> bool:
    low = str(language or "").casefold()
    return (_is_japanese(low)
            or low in ("english", "en", "eng", "auto", "")
            or low.startswith("english"))


def _clean_list(value, limit: int = 3) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    out: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def _sanitize_row(row, default_source: str) -> dict | None:
    if not isinstance(row, dict):
        return None
    word = str(row.get("word") or row.get("reading") or "").strip()
    reading = str(row.get("reading") or "").strip()
    if not word and not reading:
        return None
    meanings = _clean_list(row.get("meanings") or row.get("definitions") or [],
                          3)
    if not meanings:
        return None
    out = {
        "word": word or reading,
        "reading": reading,
        "meanings": meanings,
        "parts": _clean_list(row.get("parts") or row.get("pos") or [], 2),
        "source": str(row.get("source") or default_source or ""),
    }
    dictionary = row.get("dictionary")
    if isinstance(dictionary, str) and dictionary.strip():
        out["dictionary"] = dictionary.strip()
    return out


def _merge_rows(rows: list[dict], default_source: str = "jisho",
                limit: int = 5) -> list[dict]:
    try:
        limit = max(1, min(int(limit or 5), 50))
    except (TypeError, ValueError):
        limit = 5
    merged: list[dict] = []
    by_key: dict[tuple[str, str], dict] = {}
    for raw in rows or []:
        item = _sanitize_row(raw, default_source)
        if item is None:
            continue
        key = (item["word"].casefold(), item["reading"].casefold())
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = item
            merged.append(item)
            continue
        existing["meanings"] = _clean_list(
            list(existing.get("meanings") or []) + list(item.get("meanings") or []),
            3)
        existing["parts"] = _clean_list(
            list(existing.get("parts") or []) + list(item.get("parts") or []),
            2)
        source_parts = [s for s in str(existing.get("source") or "").split("+") if s]
        for part in str(item.get("source") or "").split("+"):
            if part and part not in source_parts:
                source_parts.append(part)
        existing["source"] = "+".join(source_parts)
        if item.get("dictionary") and not existing.get("dictionary"):
            existing["dictionary"] = item["dictionary"]
        if (item.get("dictionary") and existing.get("dictionary")
                and item["dictionary"] != existing["dictionary"]):
            names = [n.strip() for n in str(existing["dictionary"]).split("/") if n.strip()]
            if item["dictionary"] not in names:
                names.append(item["dictionary"])
            existing["dictionary"] = " / ".join(names)
    out: list[dict] = []
    for row in merged[:limit]:
        row = dict(row)
        row["meanings"] = list(row.get("meanings") or [])[:3]
        row["parts"] = list(row.get("parts") or [])[:2]
        out.append(row)
    return out


class DictionaryService:
    """Thread-safe lazy dictionary façade used by worker/API/tests."""

    def __init__(self, *, source: str = "auto", language: str = "auto",
                 jmdict_path: str = "", dict_dir: str | Path | None = None,
                 yomitan_dir: str | Path | None = None,
                 tokenizer_enabled: bool = True,
                 online_fallback: bool = True):
        self._lock = threading.RLock()
        self._source = normalize_source(source)
        self._language = str(language or "auto")
        self._jmdict_path = str(jmdict_path or "")
        self._dict_dir = str(dict_dir) if dict_dir else None
        self._yomitan_dir = str(yomitan_dir) if yomitan_dir else None
        self._tokenizer_enabled = bool(tokenizer_enabled)
        self._online_fallback = bool(online_fallback)
        self._managers: dict[tuple[str, str], jmdict.JmdictManager] = {}
        self._yomitan_store = (yomitan.YomitanStore(yomitan_dir)
                               if yomitan_dir else yomitan.get_store())

    # -- configuration -----------------------------------------------------
    def configure(self, *, source: str | None = None,
                  language: str | None = None,
                  jmdict_path: str | None = None,
                  tokenizer_enabled: bool | None = None,
                  online_fallback: bool | None = None) -> None:
        with self._lock:
            if source is not None:
                self._source = normalize_source(source)
            if language is not None:
                self._language = str(language or "auto")
            if jmdict_path is not None:
                self._jmdict_path = str(jmdict_path or "")
            if tokenizer_enabled is not None:
                self._tokenizer_enabled = bool(tokenizer_enabled)
            if online_fallback is not None:
                self._online_fallback = bool(online_fallback)

    def invalidate(self) -> None:
        with self._lock:
            for manager in self._managers.values():
                manager.invalidate()
            self._yomitan_store.invalidate()

    # -- manager helpers ---------------------------------------------------
    def _manager_for(self, jmdict_path: str | None = None,
                     dict_dir: str | Path | None = None) -> jmdict.JmdictManager:
        path_text = (str(jmdict_path) if jmdict_path is not None
                     else self._jmdict_path).strip()
        dir_text = str(dict_dir) if dict_dir is not None else self._dict_dir
        local_file = None
        data_path = dir_text or ""
        if path_text:
            candidate = Path(path_text).expanduser()
            if candidate.exists() and candidate.is_file():
                local_file = str(candidate)
            elif candidate.exists() and candidate.is_dir():
                data_path = str(candidate)
            elif candidate.suffix:
                # Configured but missing local dictionary file.
                local_file = str(candidate)
            else:
                data_path = str(candidate)
        key = (data_path or "", str(local_file or ""))
        with self._lock:
            manager = self._managers.get(key)
            if manager is None:
                manager = jmdict.JmdictManager(
                    data_dir_path=data_path or None,
                    source="jmdict",
                    local_file=local_file)
                self._managers[key] = manager
            return manager

    def _jmdict_lookup(self, word: str, language: str, limit: int,
                       jmdict_path: str | None = None,
                       dict_dir: str | Path | None = None) -> list[dict]:
        if not _is_japanese(language):
            return []
        try:
            manager = self._manager_for(jmdict_path, dict_dir)
            rows = manager.search(word, mode="auto", limit=limit)
            out = []
            for row in rows:
                row = dict(row)
                row["source"] = "jmdict"
                out.append(row)
            return out
        except Exception:
            return []

    def _yomitan_lookup(self, word: str, limit: int) -> list[dict]:
        try:
            rows = self._yomitan_store.lookup(word, limit=limit)
            out = []
            for row in rows:
                row = dict(row)
                row["source"] = "yomitan"
                out.append(row)
            return out
        except Exception:
            return []

    def _online_lookup(self, word: str, timeout: float,
                       limit: int) -> list[dict]:
        try:
            rows = jisho.lookup(word, timeout=timeout)
        except Exception:
            return []
        out: list[dict] = []
        for row in rows or []:
            if isinstance(row, dict):
                item = dict(row)
                item.setdefault("source", "jisho")
                out.append(item)
            if len(out) >= limit:
                break
        return out

    def _offline_lookup(self, word: str, language: str, limit: int,
                        *, source: str, jmdict_path: str | None = None,
                        dict_dir: str | Path | None = None) -> list[dict]:
        rows: list[dict] = []
        if source in ("auto", "offline", "all", "jmdict", "yomitan"):
            if source in ("auto", "offline", "all", "jmdict"):
                rows.extend(self._jmdict_lookup(
                    word, language, limit, jmdict_path, dict_dir))
            if source in ("auto", "offline", "all", "yomitan"):
                rows.extend(self._yomitan_lookup(word, limit))
        return _merge_rows(rows, "jmdict", limit)

    def lookup(self, word: str, *, language: str | None = None,
               source: str | None = None, timeout: float = 10.0,
               limit: int = 5, online: bool | None = None,
               offline_only: bool = False, use_tokenizer: bool | None = None,
               jmdict_path: str | None = None,
               dict_dir: str | Path | None = None) -> list[dict]:
        """Look up ``word`` and return merged, bounded, fail-soft rows."""
        query = str(word or "").strip()
        if not query:
            return []
        try:
            with self._lock:
                chosen_source = normalize_source(
                    source if source is not None else self._source)
                language_setting = (language if language is not None
                                    else self._language)
                tok_enabled = (self._tokenizer_enabled if use_tokenizer is None
                               else bool(use_tokenizer))
                allow_online = (self._online_fallback if online is None
                                else bool(online)) and not offline_only
            resolved_lang = resolve_language(language_setting, query)
            try:
                limit_i = max(1, min(int(limit or 5), 50))
            except (TypeError, ValueError):
                limit_i = 5
            rows: list[dict]
            if chosen_source == "auto":
                offline_rows = self._offline_lookup(
                    query, resolved_lang, limit_i, source="offline",
                    jmdict_path=jmdict_path, dict_dir=dict_dir)
                if offline_rows:
                    rows = offline_rows
                elif allow_online and _online_language(resolved_lang):
                    rows = _merge_rows(
                        self._online_lookup(query, timeout, limit_i),
                        "jisho", limit_i)
                else:
                    rows = []
            elif chosen_source == "offline":
                rows = self._offline_lookup(
                    query, resolved_lang, limit_i, source="offline",
                    jmdict_path=jmdict_path, dict_dir=dict_dir)
            elif chosen_source == "all":
                rows = self._offline_lookup(
                    query, resolved_lang, limit_i, source="all",
                    jmdict_path=jmdict_path, dict_dir=dict_dir)
                if allow_online and _online_language(resolved_lang):
                    rows = _merge_rows(
                        rows + self._online_lookup(query, timeout, limit_i),
                        "jmdict", limit_i)
            elif chosen_source == "jmdict":
                rows = self._offline_lookup(
                    query, resolved_lang, limit_i, source="jmdict",
                    jmdict_path=jmdict_path, dict_dir=dict_dir)
            elif chosen_source == "yomitan":
                rows = _merge_rows(
                    self._yomitan_lookup(query, limit_i), "yomitan", limit_i)
            elif chosen_source == "jisho":
                rows = (_merge_rows(
                    self._online_lookup(query, timeout, limit_i),
                    "jisho", limit_i) if allow_online else [])
            else:
                rows = []
            rows = _merge_rows(rows, "jisho", limit_i)
            tokens: list[dict] = []
            furi = ""
            if tok_enabled and _is_japanese(resolved_lang):
                try:
                    tokens = tokenizer.tokenize(query)
                    furi = tokenizer.furigana(query) if tokens else ""
                except Exception:
                    tokens, furi = [], ""
            for row in rows:
                row["tokens"] = [dict(t) for t in tokens]
                row["furigana"] = furi
            return rows
        except Exception:
            return []

    # -- offline management ------------------------------------------------
    def status(self, *, jmdict_path: str | None = None,
               dict_dir: str | Path | None = None) -> dict:
        try:
            manager = self._manager_for(jmdict_path, dict_dir)
            jm_status = manager.status()
        except Exception as exc:
            jm_status = {
                "available": False, "installed": False, "ok": False,
                "source": "jmdict", "entries": None, "bytes": 0,
                "error": str(exc),
            }
        try:
            dicts = self._yomitan_store.list()
        except Exception:
            dicts = []
        try:
            tok = tokenizer.diagnostics()
        except Exception as exc:
            tok = {"available": False, "installed": False, "error": str(exc),
                   "hint": tokenizer.MISSING_HINT, "backend": "",
                   "dictionary": ""}
        with self._lock:
            source = self._source
            language = self._language
            tokenizer_enabled = self._tokenizer_enabled
            online_fallback = self._online_fallback
        return {
            "source": source,
            "language": language,
            "online_fallback": online_fallback,
            "tokenizer_enabled": tokenizer_enabled,
            "jmdict": jm_status,
            "yomitan": {
                "count": len(dicts),
                "dictionaries": dicts,
                "dir": str(self._yomitan_store.directory),
            },
            "tokenizer": tok,
            "online": {"jisho": True},
        }

    def _capabilities_from_status(self, status: dict) -> list[dict]:
        jm = status.get("jmdict") or {}
        ym = status.get("yomitan") or {}
        tk = status.get("tokenizer") or {}
        jm_ok = bool(jm.get("available"))
        jm_entries = jm.get("entries")
        if jm_ok:
            if jm_entries is None:
                jm_detail = f"Downloaded · {jm.get('path', '')}"
            else:
                jm_detail = f"{jm_entries} entries · {jm.get('source', 'jmdict')}"
            jm_hint = ""
        else:
            jm_detail = "Not downloaded"
            jm_hint = "Download the offline dictionary from Settings → Dictionary"
        count = int(ym.get("count") or 0)
        yomitan_detail = (f"{count} imported dictionar{'y' if count == 1 else 'ies'}"
                          if count else "No imported dictionaries")
        tok_ok = bool(tk.get("available"))
        tok_detail = ("Fugashi ready" if tok_ok
                      else "Optional — tokens and furigana disabled")
        return [
            {
                "name": "JMdict offline",
                "ok": jm_ok,
                "tier": "optional",
                "detail": jm_detail,
                "hint": jm_hint,
            },
            {
                "name": "Yomitan dictionaries",
                "ok": count > 0,
                "tier": "optional",
                "detail": yomitan_detail,
                "hint": ("" if count else
                         "Import a Yomitan ZIP in Settings → Dictionary"),
            },
            {
                "name": "Japanese tokenizer",
                "ok": tok_ok,
                "tier": "optional",
                "detail": tok_detail,
                "hint": "" if tok_ok else str(tk.get("hint") or ""),
            },
        ]

    def capabilities(self, status: dict | None = None) -> list[dict]:
        try:
            snap = status if isinstance(status, dict) else self.status()
            return self._capabilities_from_status(snap)
        except Exception:
            return []

    def diagnostics(self, *, jmdict_path: str | None = None,
                    dict_dir: str | Path | None = None) -> dict:
        snap = self.status(jmdict_path=jmdict_path, dict_dir=dict_dir)
        snap["capabilities"] = self._capabilities_from_status(snap)
        return snap

    def download_jmdict(self, *, source: str = "jmdict", force: bool = False,
                        timeout: float = 90.0, url: str | None = None,
                        expected_sha256: str = "",
                        max_bytes: int | None = None,
                        min_bytes: int | None = None,
                        jmdict_path: str | None = None,
                        dict_dir: str | Path | None = None) -> dict:
        try:
            manager = self._manager_for(jmdict_path, dict_dir)
            if manager.local_file is None and source:
                manager.source = jmdict.normalize_source(source)
            manager.invalidate()
            return manager.ensure(
                source=source, force=bool(force), timeout=timeout, url=url,
                expected_sha256=expected_sha256, max_bytes=max_bytes,
                min_bytes=min_bytes)
        except Exception as exc:
            return {"ok": False, "error": str(exc), "entries": 0, "status": {}}

    def refresh_jmdict(self, **kwargs) -> dict:
        kwargs["force"] = True
        return self.download_jmdict(**kwargs)

    def import_yomitan(self, path: str | Path, **kwargs) -> dict:
        try:
            return self._yomitan_store.import_zip(path, **kwargs)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def remove_yomitan(self, identifier: str) -> dict:
        try:
            return self._yomitan_store.remove(identifier)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def list_yomitan(self) -> list[dict]:
        try:
            return self._yomitan_store.list()
        except Exception:
            return []


_default_service_lock = threading.RLock()
_default_service: DictionaryService | None = None


def get_service() -> DictionaryService:
    global _default_service
    with _default_service_lock:
        if _default_service is None:
            _default_service = DictionaryService()
        return _default_service


def reset_default_service() -> None:
    global _default_service
    with _default_service_lock:
        _default_service = None


def lookup(word: str, **kwargs) -> list[dict]:
    """Module-level unified lookup (used by legacy dict.lookup and API)."""
    return get_service().lookup(word, **kwargs)


def search(word: str, **kwargs) -> list[dict]:
    return lookup(word, **kwargs)


def status(**kwargs) -> dict:
    return get_service().status(**kwargs)


def diagnostics(**kwargs) -> dict:
    return get_service().diagnostics(**kwargs)


def capabilities(status: dict | None = None) -> list[dict]:
    return get_service().capabilities(status)


def capabilities_from_status(status: dict | None) -> list[dict]:
    return get_service()._capabilities_from_status(status or {})


def download_jmdict(**kwargs) -> dict:
    return get_service().download_jmdict(**kwargs)


def refresh_jmdict(**kwargs) -> dict:
    return get_service().refresh_jmdict(**kwargs)


def import_yomitan(path: str | Path, **kwargs) -> dict:
    return get_service().import_yomitan(path, **kwargs)


def remove_yomitan(identifier: str) -> dict:
    return get_service().remove_yomitan(identifier)


def list_yomitan() -> list[dict]:
    return get_service().list_yomitan()


def tokenize(text: str) -> list[dict]:
    return tokenizer.tokenize(text)


def furigana(text: str) -> str:
    return tokenizer.furigana(text)
