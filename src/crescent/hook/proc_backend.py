"""Injection-free memory scanner via /proc/PID/{maps,mem} (Linux-only).

Why this exists: Frida cannot inject into Wine/Proton processes in many
setups (custom loader), and attach-only hooking of RE Engine titles has no
stable entry point. Reading readable mappings from the outside needs no
agent, no game patches, and works for Proton/Wine/native targets as long as
ptrace scope permits (same user; spawning the game yourself is best).

Decodes UTF-16LE runs and applies the same game-text filter as the Frida
backend. Intended as the pragmatic Textractor-style fallback on Linux.
"""
from __future__ import annotations

import os
import re

from .base import HookBackend, HookEvent, HookStatus
from .frida_backend import _looks_like_game_text

_MAP_LINE = re.compile(r"^([0-9a-f]+)-([0-9a-f]+)\s+([rwxps-]{4})\s+\S+\s+\S+\s+\S+\s*(.*)$")


def _read_maps(pid: int) -> list[tuple[int, int, str, str]]:
    out: list[tuple[int, int, str, str]] = []
    try:
        with open(f"/proc/{pid}/maps", "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = _MAP_LINE.match(line.strip())
                if not m:
                    continue
                start, end, perms, path = m.groups()
                if "r" not in perms or "s" in perms:
                    continue
                out.append((int(start, 16), int(end, 16), perms, path or ""))
    except (FileNotFoundError, PermissionError):
        raise RuntimeError(f"cannot read maps of pid {pid} (exited or no permission)")
    return out


def scan_process_memory(pid: int, min_len: int = 4, max_regions: int = 400,
                        max_hits: int = 50, chunk: int = 0x20000) -> list[dict]:
    """Return [{text, addr}] UTF-16LE string hits from readable mappings."""
    hits: list[dict] = []
    try:
        mem = os.open(f"/proc/{pid}/mem", os.O_RDONLY)
    except (FileNotFoundError, PermissionError) as e:
        raise RuntimeError(
            f"cannot open mem of pid {pid}: {e}. "
            "Linux yama ptrace_scope=1 only allows reading descendant processes: "
            "launch the game from Crescent, or run "
            "`sudo sysctl -w kernel.yama.ptrace_scope=0` (less secure).") from e
    try:
        checked = 0
        for start, end, perms, _path in _read_maps(pid):
            size = end - start
            if size < 0x1000 or size > 0x2000000:
                continue
            if checked >= max_regions or len(hits) >= max_hits:
                break
            checked += 1
            try:
                data = os.pread(mem, min(size, chunk), start)
            except OSError:
                continue
            cur: list[str] = []
            # step 2 bytes, little-endian units
            for i in range(0, len(data) - 1, 2):
                c = data[i] | (data[i + 1] << 8)
                if c == 0:
                    if cur:
                        s = "".join(cur)
                        if _looks_like_game_text(s, min_len):
                            str_start = start + i - len(s) * 2
                            hits.append({"text": s[:300], "addr": hex(str_start)})
                            if len(hits) >= max_hits:
                                break
                        cur = []
                elif (0x20 <= c < 0x7F) or ("\u3040" <= (ch := chr(c)) <= "\u30ff") or ("\u4e00" <= ch <= "\u9fff"):
                    cur.append(chr(c))
                    if len(cur) > 300:
                        cur = cur[-300:]
                else:
                    cur = []
            if len(hits) >= max_hits:
                break
    finally:
        try:
            os.close(mem)
        except OSError:
            pass
    return hits


def search_text_in_memory(
    pid: int,
    query: str,
    *,
    max_regions: int = 400,
    max_hits: int = 30,
    chunk: int = 0x100000,
) -> list[dict]:
    """Search readable /proc/PID/mem mappings for exact UTF-8 and UTF-16LE text.

    Prioritizes writable heap/anonymous mappings where live game dialogue sits.
    """
    q = (query or "").strip()
    if not q:
        return []
    needles = [
        ("utf-8", q.encode("utf-8")),
        ("utf-16le", q.encode("utf-16-le")),
    ]
    hits: list[dict] = []
    try:
        mem = os.open(f"/proc/{pid}/mem", os.O_RDONLY)
    except (FileNotFoundError, PermissionError) as e:
        raise RuntimeError(f"cannot open mem of pid {pid}: {e}") from e
    try:
        regions = _read_maps(pid)
        # Prioritize writable anonymous / [heap] regions before .so code mappings.
        regions.sort(key=lambda r: (
            0 if ("w" in r[2] and (not r[3] or r[3] == "[heap]")) else (1 if "w" in r[2] else 2),
        ))
        checked = 0
        for start, end, _perms, _path in regions:
            size = end - start
            if size < 0x1000 or size > 0x4000000:
                continue
            if checked >= max_regions or len(hits) >= max_hits:
                break
            checked += 1
            offset = 0
            limit = min(size, 0x400000)
            overlap = max((len(n) for _, n in needles), default=0)
            seen_addrs: set[tuple[str, str]] = set()
            while offset < limit and len(hits) < max_hits:
                try:
                    data = os.pread(mem, min(limit - offset, chunk), start + offset)
                except OSError:
                    break
                if not data:
                    break
                for enc, needle in needles:
                    pos = data.find(needle)
                    while pos != -1 and len(hits) < max_hits:
                        addr = hex(start + offset + pos)
                        key = (enc, addr)
                        if key not in seen_addrs:
                            seen_addrs.add(key)
                            hits.append({
                                "addr": addr,
                                "encoding": enc,
                                "hook_code": f"R@{addr}",
                                "preview": q[:120],
                            })
                        pos = data.find(needle, pos + len(needle))
                if len(data) < chunk or offset + len(data) >= limit:
                    break
                step = max(1, len(data) - overlap)
                offset += step
    finally:
        try:
            os.close(mem)
        except OSError:
            pass
    return hits


class ProcMemBackend(HookBackend):
    """Poll-based backend: scan on demand, emit new strings via callback."""

    name = "procmem"

    def __init__(self, min_len: int = 4):
        self.min_len = min_len
        self._status = HookStatus()
        self._seen: set[str] = set()

    def available(self) -> bool:
        return os.path.isdir("/proc")

    def list_processes(self) -> list[dict]:
        out: list[dict] = []
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace") as f:
                    out.append({"pid": int(pid), "name": f.read().strip()})
            except (FileNotFoundError, PermissionError):
                continue
        return out

    def attach(self, pid_or_name: int | str, on_text) -> HookStatus:
        pid = pid_or_name if isinstance(pid_or_name, int) else self._resolve(pid_or_name)
        self._on_text = on_text
        self._status = HookStatus(attached=True, process=str(pid_or_name), pid=pid,
                                  detail="procmem poll mode; call poll()")
        self._poll_pid = pid
        return self._status

    def _resolve(self, name: str) -> int:
        for p in self.list_processes():
            if p["name"] == name or str(p["pid"]) == name:
                return p["pid"]
        # fall back to cmdline match (wine/proton processes show as exe names there)
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    if name.encode() in f.read():
                        return int(pid)
            except (FileNotFoundError, PermissionError):
                continue
        raise RuntimeError(f"process not found: {name}")

    def poll(self, max_hits: int = 20) -> list[HookEvent]:
        pid = getattr(self, "_poll_pid", None)
        if pid is None:
            raise RuntimeError("not attached; call attach() first")
        out: list[HookEvent] = []
        for h in scan_process_memory(pid, self.min_len, max_hits=max_hits):
            if h["text"] in self._seen:
                continue
            self._seen.add(h["text"])
            ev = HookEvent(text=h["text"], address=h["addr"], info="procmem")
            out.append(ev)
            cb = getattr(self, "_on_text", None)
            if callable(cb):
                cb(ev)
        return out

    def detach(self) -> None:
        self._status = HookStatus(backend=self.name)
        # A detached backend must not keep scanning the old process:
        # poll() raises "not attached" until attach() runs again.
        self._poll_pid = None

    def search_hooks(self, query: str, timeout_s: float = 10.0) -> list[dict]:
        pid = getattr(self, "_poll_pid", None)
        if pid is None:
            return []
        try:
            return search_text_in_memory(pid, query)
        except Exception:
            return []

    @property
    def status(self) -> HookStatus:
        return self._status
