"""Hook backend interface. Stdlib only."""
from __future__ import annotations

from dataclasses import dataclass, field
import time


@dataclass
class HookEvent:
    text: str
    address: str = ""
    info: str = ""
    t: float = field(default_factory=time.time)


@dataclass
class HookStatus:
    attached: bool = False
    process: str = ""
    pid: int = 0
    detail: str = ""


class HookBackend:
    name: str = "base"

    def available(self) -> bool:
        raise NotImplementedError

    def list_processes(self) -> list[dict]:
        raise NotImplementedError

    def attach(self, pid_or_name: int | str, on_text) -> HookStatus:
        raise NotImplementedError

    def detach(self) -> None:
        raise NotImplementedError

    @property
    def status(self) -> HookStatus:
        raise NotImplementedError
