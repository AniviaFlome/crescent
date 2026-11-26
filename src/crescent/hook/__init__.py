"""Textractor-style text hooking for Wine/Proton and native Linux games."""
from __future__ import annotations

from .base import HookBackend, HookEvent, HookStatus, HookThread, ProcessInfo
from .frida_backend import FridaBackend
from .hcode import ParsedHookCode, parse_hook_code, validate_hook_code
from .manager import HookManager
from .proc_backend import ProcMemBackend, scan_process_memory
from .threads import ThreadRegistry, compute_signature, compute_thread_id
from .wine_env import (
    build_in_prefix_command,
    discover_wine_engines,
    inspect_process,
    list_processes,
    parse_pe_arch,
)
from .wine_lunahook import LunaHookBridgeBackend
from .wine_textractor import TextractorCliBackend

__all__ = [
    "FridaBackend",
    "HookBackend",
    "HookEvent",
    "HookManager",
    "HookStatus",
    "HookThread",
    "LunaHookBridgeBackend",
    "ParsedHookCode",
    "ProcMemBackend",
    "ProcessInfo",
    "TextractorCliBackend",
    "ThreadRegistry",
    "build_in_prefix_command",
    "compute_signature",
    "compute_thread_id",
    "discover_wine_engines",
    "inspect_process",
    "list_processes",
    "parse_hook_code",
    "parse_pe_arch",
    "scan_process_memory",
    "validate_hook_code",
]
