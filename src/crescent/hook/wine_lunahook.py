"""Wine/Proton LunaHook JSON-lines bridge backend. Stdlib only.

Spawns crescent-lunabridge32.exe / crescent-lunabridge64.exe inside the target
game's Wine/Proton prefix, loading LunaHost32.dll / LunaHost64.dll and speaking
newline-delimited JSON on stdin/stdout.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .base import HookBackend, HookEvent, HookStatus, ProcessInfo
from .hcode import validate_hook_code
from .wine_env import (
    build_in_prefix_command,
    discover_wine_engines,
    inspect_process,
    list_processes,
)


def _to_wine_path(path: str) -> str:
    """Convert an absolute Linux POSIX path to a Wine Z:\\... path."""
    s = str(path or "").strip()
    if s.startswith("/"):
        return "Z:" + s.replace("/", "\\")
    return s


def _safe_int(val, default: int = 0) -> int:
    try:
        return int(val) if val is not None and val != "" else default
    except (TypeError, ValueError):
        return default


class LunaHookBridgeBackend(HookBackend):
    name = "lunahook"

    def __init__(
        self,
        *,
        lunahook_dir: str = "",
        wine_prefix: str = "",
        popen_fn=None,
        proc_root: Path = Path("/proc"),
    ):
        self.lunahook_dir = lunahook_dir
        self.wine_prefix = wine_prefix
        self._popen = popen_fn or subprocess.Popen
        self._proc_root = proc_root
        self._proc = None
        self._reader: threading.Thread | None = None
        self._stop_ev = threading.Event()
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._ready_msg: dict | None = None
        self._eof = False
        self._req_id = 0
        self._replies: dict[int, dict] = {}
        self._found_hooks: list[dict] = []
        self._thread_addrs: dict[str, int] = {}
        self._win_pid = 0
        self._on_text = None
        self._status = HookStatus(backend=self.name)

    def _assets(self) -> dict[str, str]:
        return discover_wine_engines(lunahook_dir=self.lunahook_dir)["lunahook"]

    def available(self) -> bool:
        if self._popen is not subprocess.Popen:
            return True
        a = self._assets()
        has_32 = bool(a.get("host32") and a.get("bridge32"))
        has_64 = bool(a.get("host64") and a.get("bridge64"))
        has_wine = bool(shutil.which("wine") or shutil.which("wine64"))
        return (has_32 or has_64) and has_wine

    def list_processes(self) -> list[dict]:
        return [
            p.to_dict()
            for p in list_processes(proc_root=self._proc_root)
            if p.kind != "native"
        ]

    def _resolve_target(self, pid_or_name: int | str) -> ProcessInfo:
        if isinstance(pid_or_name, int):
            info = inspect_process(pid_or_name, proc_root=self._proc_root)
            if info is not None:
                return info
            return ProcessInfo(pid=pid_or_name, name=str(pid_or_name), kind="wine32", arch=32)
        needle = str(pid_or_name).strip()
        if needle.isdigit():
            return self._resolve_target(int(needle))
        low = needle.lower()
        for p in list_processes(proc_root=self._proc_root):
            if p.name.lower() == low or low in p.cmdline.lower():
                return p
        raise RuntimeError(f"Proton process not found: {pid_or_name}")

    def _request(self, payload: dict, timeout_s: float = 5.0) -> dict:
        p = self._proc
        if p is None or p.stdin is None:
            raise RuntimeError("LunaHook bridge not running")
        with self._lock:
            self._req_id += 1
            rid = self._req_id
            payload = dict(payload)
            payload["id"] = rid
            raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            p.stdin.write(raw)
            p.stdin.flush()
            deadline = time.monotonic() + timeout_s
            while rid not in self._replies and not self._stop_ev.is_set() and not self._eof:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise TimeoutError(f"LunaHook bridge timeout waiting for {payload.get('cmd')}")
                self._cv.wait(timeout=rem)
            return self._replies.pop(rid, {"ok": False, "error": "bridge closed"})

    def _read_loop(self) -> None:
        p = self._proc
        if p is None or p.stdout is None:
            return
        while not self._stop_ev.is_set():
            try:
                raw = p.stdout.readline()
            except Exception:
                break
            if not raw:
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            mtype = str(msg.get("type") or "")
            if mtype == "ready":
                with self._lock:
                    self._ready_msg = msg
                    self._cv.notify_all()
            elif mtype in ("ack", "procs"):
                rid = _safe_int(msg.get("id"), 0)
                with self._lock:
                    self._replies[rid] = msg
                    self._cv.notify_all()
            elif mtype == "found_hook":
                with self._lock:
                    self._found_hooks.append({
                        "hook_code": str(msg.get("hcode") or ""),
                        "preview": str(msg.get("text") or "")[:120],
                    })
            elif mtype == "text":
                text = str(msg.get("text") or "").strip()
                if not text:
                    continue
                ev = HookEvent(
                    text=text,
                    address=str(msg.get("addr") or ""),
                    info=str(msg.get("name") or "lunahook"),
                    thread_name=str(msg.get("name") or "lunahook"),
                    hook_code=str(msg.get("hcode") or ""),
                    ctx=_safe_int(msg.get("ctx"), 0),
                    ctx2=_safe_int(msg.get("ctx2"), 0),
                    pid=_safe_int(msg.get("pid"), self._win_pid),
                )
                try:
                    from .threads import compute_thread_id
                    addr_int = int(ev.address, 0) if ev.address else 0
                    if addr_int:
                        tid = compute_thread_id(ev.pid, ev.address, ev.ctx, ev.ctx2, ev.thread_name)
                        with self._lock:
                            self._thread_addrs[tid] = addr_int
                except (ValueError, TypeError):
                    pass
                cb = self._on_text
                if cb is not None:
                    try:
                        cb(ev)
                    except Exception:
                        pass
        with self._lock:
            self._eof = True
            self._cv.notify_all()

    def attach(self, pid_or_name: int | str, on_text) -> HookStatus:
        self.detach()
        proc_info = self._resolve_target(pid_or_name)
        assets = self._assets()
        is64 = proc_info.arch == 64
        bridge_exe = assets.get("bridge64" if is64 else "bridge32")
        host_dll = assets.get("host64" if is64 else "host32")
        if self._popen is not subprocess.Popen:
            bridge_exe = bridge_exe or ("crescent-lunabridge64.exe" if is64 else "crescent-lunabridge32.exe")
            host_dll = host_dll or ("LunaHost64.dll" if is64 else "LunaHost32.dll")
        if not bridge_exe or not host_dll:
            bits = "64" if is64 else "32"
            raise RuntimeError(
                f"LunaHook ({bits}-bit) missing LunaHost{bits}.dll or crescent-lunabridge{bits}.exe. "
                "Place them in ~/.local/share/crescent/hook-engines/lunahook/ "
                "or set LunaHook directory in Settings → Advanced."
            )

        argv, env = build_in_prefix_command(
            proc_info, bridge_exe, ["--dll", _to_wine_path(host_dll)],
            wine_prefix_override=self.wine_prefix,
        )
        self._stop_ev.clear()
        self._eof = False
        self._ready_msg = None
        self._replies.clear()
        self._found_hooks.clear()
        self._thread_addrs.clear()
        self._on_text = on_text
        self._proc = self._popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        self._reader = threading.Thread(
            target=self._read_loop, name="crescent-lunahook-bridge", daemon=True
        )
        self._reader.start()

        # Wait for ready handshake
        with self._lock:
            deadline = time.monotonic() + 8.0
            while self._ready_msg is None and not self._stop_ev.is_set() and not self._eof:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    break
                self._cv.wait(timeout=rem)
            ready = self._ready_msg
        if ready is None:
            self.detach()
            raise RuntimeError("LunaHook bridge failed to start (no ready handshake)")
        if not ready.get("dll_loaded", False):
            self.detach()
            raise RuntimeError(f"LunaHook bridge could not load {host_dll}")

        # Resolve Windows PID inside the Wine prefix
        win_pid = proc_info.pid
        try:
            procs_reply = self._request({"cmd": "list_procs"}, timeout_s=4.0)
            target_base = os.path.basename(proc_info.name.replace("\\", "/")).lower()
            for row in procs_reply.get("procs") or []:
                if str(row.get("name") or "").lower() == target_base:
                    win_pid = int(row.get("pid") or win_pid)
                    break
        except Exception:
            pass

        ack = self._request({"cmd": "attach", "pid": win_pid}, timeout_s=6.0)
        if not ack.get("ok", False):
            self.detach()
            raise RuntimeError(f"LunaHook attach failed: {ack.get('error') or 'unknown error'}")

        self._win_pid = win_pid
        self._status = HookStatus(
            attached=True,
            process=proc_info.name,
            pid=proc_info.pid,
            detail=f"LunaHook ({proc_info.arch}-bit, winpid={win_pid})",
            backend=self.name,
            kind=proc_info.kind,
        )
        return self._status

    def insert_hook_code(self, code: str) -> bool:
        ok, err = validate_hook_code(code)
        if not ok:
            raise ValueError(err)
        if not self._status.attached or not self._win_pid:
            return False
        ack = self._request({"cmd": "insert_hook", "pid": self._win_pid, "code": code.strip()})
        return bool(ack.get("ok", False))

    def remove_hook(self, thread_id: str) -> bool:
        if not self._status.attached or not self._win_pid:
            return False
        with self._lock:
            addr = self._thread_addrs.get(str(thread_id or ""))
        if addr is None:
            raw = str(thread_id or "").strip()
            if not raw.lower().startswith("0x"):
                return False
            try:
                addr = int(raw, 16)
            except ValueError:
                return False
        ack = self._request({"cmd": "remove_hook", "pid": self._win_pid, "addr": addr})
        return bool(ack.get("ok", False))

    def search_hooks(self, query: str, timeout_s: float = 5.0) -> list[dict]:
        q = (query or "").strip()
        if not q or not self._status.attached or not self._win_pid:
            return []
        with self._lock:
            self._found_hooks.clear()
        ack = self._request(
            {"cmd": "find_hooks", "pid": self._win_pid, "text": q},
            timeout_s=max(2.0, float(timeout_s)),
        )
        if not ack.get("ok", False):
            return []
        with self._lock:
            return list(self._found_hooks)

    def detach(self) -> None:
        self._stop_ev.set()
        p = self._proc
        self._proc = None
        if p is not None:
            try:
                if p.stdin is not None:
                    with self._lock:
                        if self._win_pid:
                            p.stdin.write((json.dumps({"cmd": "detach", "pid": self._win_pid}) + "\n").encode())
                        p.stdin.write(b'{"cmd":"quit"}\n')
                        p.stdin.flush()
            except Exception:
                pass
            try:
                p.terminate()
                p.wait(timeout=1.5)
            except Exception:
                try:
                    p.kill()
                    p.wait(timeout=1.0)
                except Exception:
                    pass
            for pipe in (getattr(p, "stdin", None), getattr(p, "stdout", None), getattr(p, "stderr", None)):
                if pipe is not None:
                    try:
                        pipe.close()
                    except Exception:
                        pass
        reader = self._reader
        self._reader = None
        if reader is not None and reader is not threading.current_thread():
            reader.join(timeout=1.0)
        self._win_pid = 0
        self._status = HookStatus(backend=self.name)

    @property
    def status(self) -> HookStatus:
        return self._status
