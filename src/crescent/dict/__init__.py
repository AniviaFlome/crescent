"""Dictionary package (unified service, offline data and Yomitan import)."""
from __future__ import annotations

from .jisho import lookup as jisho_lookup
from .service import (
    DictionaryService,
    capabilities,
    diagnostics,
    download_jmdict,
    furigana,
    get_service,
    import_yomitan,
    lookup,
    remove_yomitan,
    status,
    tokenize,
)

__all__ = [
    "DictionaryService",
    "capabilities",
    "diagnostics",
    "download_jmdict",
    "furigana",
    "get_service",
    "import_yomitan",
    "jisho_lookup",
    "lookup",
    "remove_yomitan",
    "status",
    "tokenize",
]
