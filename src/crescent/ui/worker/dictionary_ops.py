"""Dictionary request helpers for the background worker."""
from __future__ import annotations


def dict_config(cfg, profile) -> tuple[str, str, str, bool, bool]:
    source = str(getattr(cfg, "dict_source", "auto") or "auto")
    path = str(getattr(cfg, "dict_jmdict_path", "") or "")
    online = bool(getattr(cfg, "dict_online_fallback", True))
    use_tokenizer = bool(getattr(cfg, "dict_tokenizer", True))
    language = ""
    if profile is not None:
        language = str(getattr(profile, "src_lang", "") or "")
    if not language and cfg is not None:
        language = str(getattr(cfg, "src_lang", "") or "")
    return source, language or "auto", path, online, use_tokenizer


def dict_status_snapshot(cfg) -> dict:
    from ...dict import service as dict_service
    path = str(getattr(cfg, "dict_jmdict_path", "") or "") or None
    return dict_service.diagnostics(jmdict_path=path)


def lookup_word(cfg, profile, word: str):
    from ...dict import service as dict_service
    source, language, path, online, use_tokenizer = dict_config(cfg, profile)
    return dict_service.lookup(
        word,
        language=language,
        source=source,
        timeout=10.0,
        limit=5,
        online=online,
        use_tokenizer=use_tokenizer,
        jmdict_path=path or None,
    )[:5]


def download_jmdict(cfg, force: bool) -> tuple[bool, str, dict]:
    try:
        from ...dict import service as dict_service
        path = str(getattr(cfg, "dict_jmdict_path", "") or "") or None
        result = dict_service.download_jmdict(
            source="jmdict", force=bool(force), jmdict_path=path)
        ok = bool(result.get("ok"))
        if ok:
            entries = result.get("entries")
            detail = f" ({entries} entries)" if entries else ""
            message = ("Offline dictionary updated" if force
                       else "Offline dictionary ready") + detail
        else:
            message = str(result.get("error") or "Dictionary download failed")
        return ok, message, dict_status_snapshot(cfg)
    except Exception as e:
        return False, str(e), {}


def import_yomitan(cfg, path: str) -> tuple[bool, str, dict]:
    try:
        from ...dict import service as dict_service
        result = dict_service.import_yomitan(path)
        ok = bool(result.get("ok"))
        if ok:
            title = str(result.get("title") or "dictionary")
            entries = result.get("entries")
            detail = f" ({entries} entries)" if entries else ""
            message = f"Imported Yomitan dictionary: {title}{detail}"
        else:
            message = str(result.get("error") or "Yomitan import failed")
        return ok, message, dict_status_snapshot(cfg)
    except Exception as e:
        return False, str(e), {}


def remove_yomitan(cfg, identifier: str) -> tuple[bool, str, dict]:
    try:
        from ...dict import service as dict_service
        result = dict_service.remove_yomitan(identifier)
        ok = bool(result.get("ok"))
        if ok:
            title = str(result.get("title") or result.get("id")
                        or identifier)
            message = f"Removed Yomitan dictionary: {title}"
        else:
            message = str(result.get("error") or "Yomitan remove failed")
        return ok, message, dict_status_snapshot(cfg)
    except Exception as e:
        return False, str(e), {}
