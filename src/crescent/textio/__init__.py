"""Text I/O sources."""
from __future__ import annotations

from .clipboard import read_clipboard, write_clipboard
from .filetrans import iter_file_texts, write_translated

__all__ = ["read_clipboard", "write_clipboard", "iter_file_texts", "write_translated"]
