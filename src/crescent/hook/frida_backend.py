"""Frida attach backend (lazy import, attach-only).

Never spawns/kills the game and never manages Frida installation:
- frida Python package must already be installed (pip extra `hook`)
- attach by PID or exact process name
- JS agent chosen by kind: il2cpp | mono | scanner
- text messages filtered (min length, CJK/latin mix) and deduped
"""
from __future__ import annotations

import time

from .base import HookBackend, HookEvent, HookStatus
from .unity import build_agent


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

    def __init__(self, kind: str = "il2cpp", min_len: int = 2, frida_mod=None):
        self.kind = kind
        self.min_len = min_len
        self._frida = frida_mod  # injectable for tests
        self._session = None
        self._script = None
        self._status = HookStatus()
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
            raise RuntimeError(f"frida attach failed ({pid_or_name}): {e}") from e
        script = session.create_script(build_agent(self.kind))
        status = HookStatus(attached=False, process=label, pid=pid)

        def _on_message(message, data):
            try:
                payload = (message or {}).get("payload", {})
                if (message or {}).get("type") == "error":
                    status.detail = str(payload)
                    return
                text = str((payload or {}).get("text", ""))
                if not _looks_like_game_text(text, self.min_len):
                    return
                now = time.time()
                if text == self._last_text and now - self._last_time < 1.0:
                    return
                self._last_text, self._last_time = text, now
                on_text(HookEvent(text=text, address=str((payload or {}).get("addr", "")),
                                  info=str((payload or {}).get("from", self.kind))))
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
        self._status = HookStatus(attached=True, process=label, pid=pid,
                                  detail=f"kind={self.kind}")
        return self._status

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
            self._status = HookStatus()

    @property
    def status(self) -> HookStatus:
        return self._status
