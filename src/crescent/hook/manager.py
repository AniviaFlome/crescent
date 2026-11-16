"""Hook manager: owns one backend, forwards events to a callback/queue."""
from __future__ import annotations

from collections import deque

from .base import HookBackend, HookEvent, HookStatus
from .frida_backend import FridaBackend


class HookManager:
    def __init__(self, backend: HookBackend | None = None, history: int = 50):
        self.backend = backend or FridaBackend()
        self.events: deque[HookEvent] = deque(maxlen=history)
        self.errors: list[str] = []

    def start(self, target: int | str, kind: str | None = None) -> HookStatus:
        if kind and hasattr(self.backend, "kind"):
            try:
                self.backend.kind = kind  # type: ignore
            except Exception:
                pass
        try:
            return self.backend.attach(target, self._on_text)
        except Exception as e:
            self.errors.append(str(e))
            raise

    def _on_text(self, ev: HookEvent) -> None:
        if self.events and self.events[-1].text == ev.text:
            return
        self.events.append(ev)

    def stop(self) -> None:
        try:
            self.backend.detach()
        except Exception as e:
            self.errors.append(str(e))

    @property
    def last_text(self) -> str:
        return self.events[-1].text if self.events else ""
