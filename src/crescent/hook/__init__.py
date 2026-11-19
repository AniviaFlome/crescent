"""Textractor-style memory hook (experimental).

Linux cannot use Win32 DLL injection. This package provides a Frida-based
backend aimed at the Proton Ace Attorney Unity build (attach-only, no game
patches), plus a generic UTF-16LE scanner fallback.

Status: scaffold + unit-tested with mocked Frida. NOT yet validated against
the live game — OCR remains the supported v1 path.
"""
from __future__ import annotations

from .base import HookBackend, HookEvent, HookStatus
from .frida_backend import FridaBackend
from .manager import HookManager
from .proc_backend import ProcMemBackend, scan_process_memory

__all__ = [
           "FridaBackend",
           "HookBackend",
           "HookEvent",
           "HookManager",
           "HookStatus",
           "ProcMemBackend",
           "scan_process_memory",
]
