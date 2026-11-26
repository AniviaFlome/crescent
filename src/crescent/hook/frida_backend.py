"""Frida attach backend (lazy import, attach-only, multi-thread).

Never spawns/kills the game and never manages Frida installation:
- frida Python package must already be installed (pip extra `hook`)
- attach by PID or exact process name
- JS agent chosen by kind: auto | il2cpp | mono | scanner
- caller returnAddress splits noisy string hooks into Textractor threads
- supports live H-code insertion and memory text search via rpc.exports
"""
from __future__ import annotations

import time
from pathlib import Path

from .base import HookBackend, HookEvent, HookStatus
from .hcode import parse_hook_code
from .native_agents import build_native_agent


def read_ptrace_scope() -> int | None:
    """Return Linux /proc/sys/kernel/yama/ptrace_scope value, or None."""
    try:
        raw = Path("/proc/sys/kernel/yama/ptrace_scope").read_text(encoding="utf-8").strip()
        return int(raw)
    except (OSError, ValueError):
        return None


def _looks_like_game_text(s: str, min_len: int = 2) -> bool:
    s = (s or "").strip()
    if len(s) < min_len or len(s) > 500:
        return False
    cjk = sum(1 for c in s if ("\u3040" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff"))
    latin = sum(1 for c in s if c.isascii() and c.isalnum())
    if cjk >= 2:
        return True
    return latin >= 8 and len(s) <= 300


class FridaBackend(HookBackend):
    name = "frida"

    def __init__(
        self,
        kind: str = "il2cpp",
        min_len: int = 2,
        frida_mod=None,
        include_freetype: bool = False,
    ):
        self.kind = kind
        self.min_len = min_len
        self.include_freetype = bool(include_freetype)
        self._frida = frida_mod  # injectable for tests
        self._session = None
        self._script = None
        self._status = HookStatus(backend=self.name)
        self._last_text = ""
        self._last_time = 0.0

    def available(self) -> bool:
        try:
            import frida  # noqa: F401 — the import IS the probe
            return True
        except Exception:
            return self._frida is not None

    def _mod(self):
        if self._frida is not None:
            return self._frida
        import frida  # type: ignore
        return frida

    def list_processes(self) -> list[dict]:
        frida = self._mod()
        try:
            dev = frida.get_local_device()
            return [{"pid": p.pid, "name": p.name} for p in dev.enumerate_processes()]
        except Exception as e:
            raise RuntimeError(f"frida enumerate failed: {e}") from e

    def attach(self, pid_or_name: int | str, on_text) -> HookStatus:
        self.detach()
        frida = self._mod()
        try:
            if isinstance(pid_or_name, int):
                session = frida.attach(pid_or_name)
                label = str(pid_or_name)
                pid = pid_or_name
            else:
                session = frida.attach(pid_or_name)
                label, pid = str(pid_or_name), 0
        except Exception as e:
            scope = read_ptrace_scope()
            hint = ""
            if scope and scope >= 1:
                hint = (
                    " (Linux yama ptrace_scope=" + str(scope)
                    + ": use `crescent --launch-hook` for LD_PRELOAD, or "
                    "temporarily set `sudo sysctl -w kernel.yama.ptrace_scope=0`)"
                )
            raise RuntimeError(f"frida attach failed ({pid_or_name}): {e}{hint}") from e
        agent_src = build_native_agent(self.kind, include_freetype=self.include_freetype)
        script = session.create_script(agent_src)
        self._thread_keys: dict[str, str] = {}

        def _on_message(message, data):
            try:
                payload = (message or {}).get("payload", {})
                if (message or {}).get("type") == "error":
                    self._status.detail = str(payload or (message or {}).get("description", "script error"))
                    return
                if not isinstance(payload, dict):
                    return
                if payload.get("type") in ("hooked", "ready", "missing"):
                    return
                text = str(payload.get("text", ""))
                fragment = bool(payload.get("fragment", False))
                if not fragment and not _looks_like_game_text(text, self.min_len):
                    return
                now = time.time()
                if not fragment and text == self._last_text and now - self._last_time < 1.0:
                    return
                self._last_text, self._last_time = text, now
                ctx_raw = str(payload.get("ctx") or "0x0")
                try:
                    ctx_val = int(ctx_raw, 16) if ctx_raw.startswith("0x") else int(ctx_raw)
                except ValueError:
                    ctx_val = 0
                fn_name = str(payload.get("from", self.kind))
                addr_str = str(payload.get("addr", ""))
                if addr_str:
                    from .threads import compute_thread_id
                    tid = compute_thread_id(pid, addr_str, ctx_val, 0, fn_name)
                    self._thread_keys[tid] = addr_str
                on_text(HookEvent(
                    text=text,
                    address=addr_str,
                    info=fn_name,
                    thread_name=fn_name,
                    hook_code=str(payload.get("hcode", "")),
                    ctx=ctx_val,
                    pid=pid,
                    fragment=fragment,
                ))
            except Exception:
                pass

        script.on("message", _on_message)
        try:
            script.load()
        except Exception as e:
            try:
                session.detach()
            except Exception:
                pass
            raise RuntimeError(f"frida script load failed: {e}") from e
        self._session, self._script = session, script
        self._status = HookStatus(
            attached=True,
            process=label,
            pid=pid,
            detail=f"kind={self.kind}",
            backend=self.name,
            kind="native",
        )
        return self._status

    def _exports(self):
        if self._script is None:
            return None
        return getattr(self._script, "exports_sync", None) or getattr(self._script, "exports", None)

    def insert_hook_code(self, code: str) -> bool:
        parsed = parse_hook_code(code)
        exp = self._exports()
        if exp is None or not hasattr(exp, "insert_hook"):
            return False
        spec = {
            "raw": parsed.raw,
            "module": parsed.module,
            "function": parsed.function,
            "address": parsed.address,
            "encoding": parsed.encoding,
            "isString": parsed.is_string,
            "dataOffset": parsed.data_offset,
            "dataIndirect": parsed.data_indirect,
        }
        return bool(exp.insert_hook(spec))

    def remove_hook(self, thread_id: str) -> bool:
        exp = self._exports()
        if exp is None or not hasattr(exp, "remove_hook"):
            return False
        key = getattr(self, "_thread_keys", {}).get(thread_id, thread_id)
        return bool(exp.remove_hook(key))

    def search_hooks(self, query: str, timeout_s: float = 10.0) -> list[dict]:
        q = (query or "").strip()
        exp = self._exports()
        if not q or exp is None or not hasattr(exp, "search_text"):
            return []
        try:
            return list(exp.search_text(q, 30) or [])
        except Exception:
            return []

    def detach(self) -> None:
        try:
            if self._script is not None:
                try:
                    self._script.unload()
                except Exception:
                    pass
            if self._session is not None:
                try:
                    self._session.detach()
                except Exception:
                    pass
        finally:
            self._session, self._script = None, None
            self._status = HookStatus(backend=self.name)

    @property
    def status(self) -> HookStatus:
        return self._status
