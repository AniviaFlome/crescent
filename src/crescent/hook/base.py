"""Hook backend interface and shared models. Stdlib only."""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class ProcessInfo:
    pid: int
    name: str
    cmdline: str = ""
    kind: str = "native"  # native | wine32 | wine64 | proton32 | proton64
    engine_hint: str = ""
    wine_prefix: str = ""
    steam_appid: str = ""
    steam_compat_tool_paths: str = ""
    exe_path: str = ""
    arch: int = 64
    wine_loader: str = ""
    wineserver: str = ""
    in_pressure_vessel: bool = False

    def to_dict(self) -> dict:
        return {
            "pid": int(self.pid),
            "name": str(self.name),
            "cmdline": str(self.cmdline),
            "kind": str(self.kind),
            "engine_hint": str(self.engine_hint),
            "wine_prefix": str(self.wine_prefix),
            "steam_appid": str(self.steam_appid),
            "exe_path": str(self.exe_path),
            "arch": int(self.arch),
        }


@dataclass
class HookThread:
    thread_id: str
    pid: int = 0
    name: str = ""
    hook_code: str = ""
    address: str = ""
    ctx: int = 0
    ctx2: int = 0
    signature: str = ""
    selected: bool = False
    last_text: str = ""
    preview: str = ""
    count: int = 0
    last_time: float = 0.0
    backend: str = ""


@dataclass
class HookEvent:
    text: str
    address: str = ""
    info: str = ""
    t: float = field(default_factory=time.time)
    thread_id: str = ""
    thread_name: str = ""
    hook_code: str = ""
    ctx: int = 0
    ctx2: int = 0
    pid: int = 0
    fragment: bool = False


@dataclass
class HookStatus:
    attached: bool = False
    process: str = ""
    pid: int = 0
    detail: str = ""
    backend: str = ""
    kind: str = ""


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

    def insert_hook_code(self, code: str) -> bool:
        return False

    def remove_hook(self, thread_id: str) -> bool:
        return False

    def search_hooks(self, query: str, timeout_s: float = 10.0) -> list[dict]:
        return []

    def capabilities(self) -> dict:
        return {"name": self.name, "available": bool(self.available())}
