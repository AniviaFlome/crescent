"""Hook manager: owns one backend + ThreadRegistry and forwards lines."""
from __future__ import annotations

from collections import deque

from .base import HookBackend, HookEvent, HookStatus, HookThread
from .frida_backend import FridaBackend
from .threads import ThreadRegistry


class HookManager:
    def __init__(
        self,
        backend: HookBackend | None = None,
        history: int = 50,
        flush_ms: int = 0,
    ):
        self.backend = backend or FridaBackend()
        self.events: deque[HookEvent] = deque(maxlen=history)
        self.errors: list[str] = []
        self._on_line_cb = None
        self._on_threads_cb = None
        self.registry = ThreadRegistry(
            flush_ms=flush_ms,
            on_thread_update=self._handle_thread_update,
            on_selected_line=self._handle_selected_line,
        )

    def set_callbacks(self, *, on_line=None, on_threads_changed=None) -> None:
        self._on_line_cb = on_line
        self._on_threads_cb = on_threads_changed

    def set_flush_ms(self, flush_ms: int) -> None:
        self.registry.set_flush_ms(flush_ms)

    def set_saved_signatures(self, signatures: list[str] | tuple[str, ...]) -> None:
        self.registry.set_saved_signatures(signatures)

    def start(self, target: int | str, kind: str | None = None) -> HookStatus:
        if kind and hasattr(self.backend, "kind"):
            try:
                self.backend.kind = kind  # type: ignore[attr-defined]
            except Exception:
                pass
        self.registry.clear()
        try:
            st = self.backend.attach(target, self._on_text)
            if not st.backend:
                st.backend = getattr(self.backend, "name", "")
            return st
        except Exception as e:
            self.errors.append(str(e))
            raise

    def _on_text(self, ev: HookEvent) -> None:
        if not (self.events and self.events[-1].text == ev.text):
            self.events.append(ev)
        self.registry.offer(ev, backend=getattr(self.backend, "name", ""))

    def _handle_thread_update(self, _thread: HookThread) -> None:
        cb = self._on_threads_cb
        if cb is not None:
            try:
                cb()
            except Exception:
                pass

    def _handle_selected_line(self, thread: HookThread, text: str) -> None:
        cb = self._on_line_cb
        if cb is not None:
            try:
                cb(thread, text)
            except Exception:
                pass

    def threads(self) -> list[HookThread]:
        return self.registry.threads()

    def select_thread(self, thread_id: str, multi: bool = False) -> list[HookThread]:
        res = self.registry.select(thread_id, multi=multi)
        self._handle_thread_update(HookThread(thread_id=thread_id))
        return res

    def selected_signatures(self) -> list[str]:
        return self.registry.selected_signatures()

    def insert_hook_code(self, code: str) -> bool:
        from .hcode import validate_hook_code

        ok, err = validate_hook_code(code)
        if not ok:
            self.errors.append(err)
            raise ValueError(err)
        return bool(self.backend.insert_hook_code(code.strip()))

    def apply_hook_codes(self, codes: list[str]) -> int:
        applied = 0
        for code in codes or []:
            c = str(code or "").strip()
            if not c:
                continue
            try:
                if self.insert_hook_code(c):
                    applied += 1
            except Exception as e:
                self.errors.append(str(e))
        return applied

    def remove_hook(self, thread_id: str) -> bool:
        ok = bool(self.backend.remove_hook(thread_id))
        self.registry.remove_thread(thread_id)
        self._handle_thread_update(HookThread(thread_id=thread_id))
        return ok

    def search_hooks(self, query: str, timeout_s: float = 10.0) -> list[dict]:
        return list(self.backend.search_hooks(query, timeout_s=timeout_s))

    def flush_now(self) -> list[tuple[HookThread, str]]:
        return self.registry.flush_now()

    def stop(self) -> None:
        try:
            self.backend.detach()
        except Exception as e:
            self.errors.append(str(e))
        finally:
            self.registry.close()

    @property
    def last_text(self) -> str:
        sel = self.registry.selected_threads()
        for t in sel:
            if t.last_text:
                return t.last_text
        return self.events[-1].text if self.events else ""

    @classmethod
    def select_backend(
        cls,
        target: int | str | None = None,
        *,
        backend_name: str = "auto",
        cfg=None,
        wine_prefix: str = "",
    ) -> HookBackend:
        from .wine_env import inspect_process, list_processes
        from .wine_lunahook import LunaHookBridgeBackend
        from .wine_textractor import TextractorCliBackend

        name = (backend_name or "auto").strip().lower()
        luna_dir = str(getattr(cfg, "hook_lunahook_dir", "") or "") if cfg is not None else ""
        tr_dir = str(getattr(cfg, "hook_textractor_dir", "") or "") if cfg is not None else ""

        if name == "lunahook":
            return LunaHookBridgeBackend(lunahook_dir=luna_dir, wine_prefix=wine_prefix)
        if name == "textractor":
            return TextractorCliBackend(textractor_dir=tr_dir, wine_prefix=wine_prefix)
        if name == "ldpreload":
            from .preload_backend import PreloadSocketBackend
            return PreloadSocketBackend()
        if name == "cdp":
            from .cdp_backend import CdpBackend
            return CdpBackend()
        if name == "websocket":
            from .passive import WebSocketHookBackend
            ws_mode = str(getattr(cfg, "hook_ws_mode", "client") or "client") if cfg is not None else "client"
            ws_url = str(getattr(cfg, "hook_ws_url", "ws://127.0.0.1:6677") or "ws://127.0.0.1:6677") if cfg is not None else "ws://127.0.0.1:6677"
            return WebSocketHookBackend(mode=ws_mode, url=ws_url)
        if name == "clipboard":
            from .passive import ClipboardWatchBackend
            return ClipboardWatchBackend()
        if name == "frida":
            return FridaBackend(kind="auto")
        if name == "procmem":
            from .proc_backend import ProcMemBackend
            return ProcMemBackend()

        # Auto-select based on target classification (Wine/Proton vs native ELF).
        is_wine = False
        info = None
        if target is not None:
            if isinstance(target, int):
                info = inspect_process(target)
            elif str(target).strip().isdigit():
                info = inspect_process(int(str(target).strip()))
            else:
                low = str(target).strip().lower()
                for p in list_processes():
                    if p.name.lower() == low or low in p.cmdline.lower():
                        info = p
                        break
            if (info is not None and info.kind != "native") or (
                isinstance(target, str) and target.strip().lower().endswith(".exe")
            ):
                is_wine = True

        if is_wine:
            luna = LunaHookBridgeBackend(lunahook_dir=luna_dir, wine_prefix=wine_prefix)
            if luna.available():
                return luna
            tr = TextractorCliBackend(textractor_dir=tr_dir, wine_prefix=wine_prefix)
            if tr.available():
                return tr

        if info is not None and (
            info.engine_hint == "rpgmaker" or "--remote-debugging-port" in info.cmdline
        ):
            from .cdp_backend import CdpBackend
            return CdpBackend()

        frida_be = FridaBackend(kind="auto")
        if frida_be.available():
            return frida_be
        from .proc_backend import ProcMemBackend
        return ProcMemBackend()
