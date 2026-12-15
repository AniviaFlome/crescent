"""Text I/O sources."""
from __future__ import annotations

from .clipboard import read_clipboard, write_clipboard
from .filetrans import iter_file_texts, write_translated
from .transmem import TranslationMemory, TranslationMemoryEntry

__all__ = ["TranslationMemory", "TranslationMemoryEntry", "iter_file_texts",
           "read_clipboard", "write_clipboard", "write_translated"]
