"""Translation-memory lookup and exchange helpers."""
from __future__ import annotations


def job_translation_memory(chain, store_path: str | None = None):
    """Use the chain's shared TM; fall back to a fresh store for stubs."""
    if hasattr(chain, "translation_memory"):
        return getattr(chain, "translation_memory", None)
    try:
        from ...textio.transmem import TranslationMemory
        return TranslationMemory(store_path or None)
    except Exception:
        return None


def memory_lookup(chain, src: str, dst: str, text: str,
                  store_path: str | None = None, *,
                  tm_getter=None) -> str | None:
    if hasattr(chain, "translation_memory"):
        return None  # the real chain performs TM lookup before cache/providers
    if tm_getter is None:
        tm_getter = job_translation_memory
    tm = tm_getter(chain, store_path)
    if tm is None:
        return None
    try:
        hit = tm.lookup(src, dst, text)
    except Exception:
        return None
    if hit is None or not str(hit).strip():
        return None
    return str(hit)


def import_translation_memory(source_path: str, kind: str = "auto",
                              memory_path: str = "") -> tuple[bool, str, dict]:
    try:
        from ...textio.transmem import TranslationMemory
        tm = TranslationMemory(memory_path or None)
        k = str(kind or "auto").strip().lower()
        if k == "csv":
            count = tm.import_csv(source_path)
        elif k == "tmx":
            count = tm.import_tmx(source_path)
        else:
            count = tm.import_auto(source_path)
        errors = list(getattr(tm, "last_import_errors", []) or [])
        stats = tm.stats()
        stats["imported"] = int(count)
        if errors and count == 0:
            return False, errors[0], stats
        return (
            True,
            (f"Imported {count} translation memory entr"
             f"{'y' if count == 1 else 'ies'}"),
            stats,
        )
    except Exception as exc:
        return False, str(exc)[:240], {}


def export_translation_memory(dest_path: str, kind: str = "auto",
                              memory_path: str = "") -> tuple[bool, str, dict]:
    try:
        from ...textio.transmem import TranslationMemory
        tm = TranslationMemory(memory_path or None)
        k = str(kind or "auto").strip().lower()
        if k == "auto":
            low = str(dest_path or "").lower()
            k = "tmx" if low.endswith((".tmx", ".xml")) else "csv"
        if k == "tmx":
            count = tm.export_tmx(dest_path)
        else:
            count = tm.export_csv(dest_path)
        stats = tm.stats()
        stats["exported"] = int(count)
        return (
            True,
            (f"Exported {count} translation memory entr"
             f"{'y' if count == 1 else 'ies'}"),
            stats,
        )
    except Exception as exc:
        return False, str(exc)[:240], {}


def translation_memory_stats(memory_path: str = "") -> dict:
    try:
        from ...textio.transmem import TranslationMemory
        tm = TranslationMemory(memory_path or None)
        return tm.stats()
    except Exception as exc:
        return {"entries": 0, "count": 0, "lookups": 0, "hits": 0,
                "misses": 0, "error": str(exc)[:200]}
