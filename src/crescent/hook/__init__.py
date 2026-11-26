"""Textractor-style text hooking for Wine/Proton and native Linux games."""
from __future__ import annotations

from .base import HookBackend, HookEvent, HookStatus, HookThread, ProcessInfo
from .frida_backend import FridaBackend
from .hcode import ParsedHookCode, parse_hook_code, validate_hook_code
from .manager import HookManager
from .proc_backend import ProcMemBackend, scan_process_memory
from .threads import ThreadRegistry, compute_signature, compute_thread_id

__all__ = [
    "FridaBackend",
    "HookBackend",
    "HookEvent",
    "HookManager",
    "HookStatus",
    "HookThread",
    "ParsedHookCode",
    "ProcMemBackend",
    "ProcessInfo",
    "ThreadRegistry",
    "compute_signature",
    "compute_thread_id",
    "parse_hook_code",
    "scan_process_memory",
    "validate_hook_code",
]
