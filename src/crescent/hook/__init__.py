"""Textractor-style text hooking for Wine/Proton and native Linux games."""
from __future__ import annotations

from .base import HookBackend, HookEvent, HookStatus, HookThread, ProcessInfo
from .cdp_backend import CdpBackend
from .frida_backend import FridaBackend, read_ptrace_scope
from .hcode import ParsedHookCode, parse_hook_code, validate_hook_code
from .manager import HookManager
from .passive import ClipboardWatchBackend, WebSocketHookBackend
from .preload_backend import (
    PreloadSocketBackend,
    ensure_preload_library,
    find_preload_library,
    launch_with_hook,
)
from .proc_backend import ProcMemBackend, scan_process_memory, search_text_in_memory
from .setup import (
    SetupReport,
    build_hook_setup_report,
    detect_flatpak,
    find_host_helper,
    flatpak_guidance,
    flatpak_sandbox_capabilities,
    flatpak_spawn_path,
    install_bundled_bridge,
)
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
    "CdpBackend",
    "ClipboardWatchBackend",
    "FridaBackend",
    "HookBackend",
    "HookEvent",
    "HookManager",
    "HookStatus",
    "HookThread",
    "LunaHookBridgeBackend",
    "ParsedHookCode",
    "PreloadSocketBackend",
    "ProcMemBackend",
    "ProcessInfo",
    "SetupReport",
    "TextractorCliBackend",
    "ThreadRegistry",
    "WebSocketHookBackend",
    "build_hook_setup_report",
    "build_in_prefix_command",
    "compute_signature",
    "compute_thread_id",
    "detect_flatpak",
    "discover_wine_engines",
    "ensure_preload_library",
    "find_host_helper",
    "find_preload_library",
    "flatpak_guidance",
    "flatpak_sandbox_capabilities",
    "flatpak_spawn_path",
    "inspect_process",
    "install_bundled_bridge",
    "launch_with_hook",
    "list_processes",
    "parse_hook_code",
    "parse_pe_arch",
    "read_ptrace_scope",
    "scan_process_memory",
    "search_text_in_memory",
    "validate_hook_code",
]
