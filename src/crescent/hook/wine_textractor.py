"""Wine/Proton TextractorCLI.exe stdio hook backend. Stdlib only.

Spawns upstream x86/TextractorCLI.exe (for PE32 games) or x64/TextractorCLI.exe
(for PE32+ games) inside the target game's exact Wine/Proton prefix, attaches
by Windows PID, parses [handle:pid:addr:ctx:ctx2:name:hcode] lines into
structured HookEvents, and supports live H-code insertion.
"""
from __future__ import annotations

import csv
import io
import os
import re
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

# TextractorCLI line format:
# [handle:pid:addr:ctx:ctx2:name:hcode] text
_LINE_RE = re.compile(
    r"^\[([0-9A-Fa-f]+):([0-9A-Fa-f]+):([0-9A-Fa-f]+):([0-9A-Fa-f]+):([0-9A-Fa-f]+):([^:\]]*):([^\]]*)\]\s*(.*)$"
)
_IGNORE_THREADS = frozenset({"console", "clipboard"})


def decode_textractor_chunk(raw: bytes) -> str:
    """Decode TextractorCLI output (UTF-16LE with/without BOM, or UTF-8)."""
    if not raw:
        return ""
    if raw.startswith(b"\xff\xfe"):
        return raw.decode("utf-16-le", errors="replace").lstrip("\ufeff")
    # Heuristic: NUL bytes in odd positions indicate UTF-16LE (TextractorCLI default on Windows)
    if len(raw) >= 4 and raw[1::2].count(0) > len(raw) // 6:
        even_len = len(raw) - (len(raw) % 2)
        return raw[:even_len].decode("utf-16-le", errors="replace")
    return raw.decode("utf-8", errors="replace")


def parse_textractor_line(line: str) -> HookEvent | None:
    """Parse one TextractorCLI output line into a HookEvent, or None."""
    s = (line or "").strip()
    if not s:
        return None
    m = _LINE_RE.match(s)
    if not m:
        return None
    handle_hex, pid_hex, addr_hex, ctx_hex, ctx2_hex, name, hcode, text = m.groups()
    if not text.strip():
        return None
    if name.strip().lower() in _IGNORE_THREADS:
        return None
    try:
        pid = int(pid_hex, 16)
    except ValueError:
        pid = 0
    try:
        ctx = int(ctx_hex, 16)
    except ValueError:
        ctx = 0
    try:
        ctx2 = int(ctx2_hex, 16)
    except ValueError:
        ctx2 = 0
    return HookEvent(
        text=text.strip(),
        address=f"0x{addr_hex.lower()}",
        info=name.strip() or "textractor",
        thread_id=f"tr-{handle_hex.lower()}",
        thread_name=name.strip() or "textractor",
        hook_code=hcode.strip(),
        ctx=ctx,
        ctx2=ctx2,
        pid=pid,
    )


def _parse_tasklist_csv(output: str, exe_name: str) -> int | None:
    target = os.path.basename(exe_name.replace("\\", "/")).lower()
    if not target:
        return None
    for row in csv.reader(io.StringIO(output or "")):
        if len(row) >= 2 and row[0].strip().lower() == target:
            try:
                return int(row[1].strip())
            except ValueError:
                continue
    return None


class TextractorCliBackend(HookBackend):
    name = "textractor"

    def __init__(
        self,
        *,
        textractor_dir: str = "",
        wine_prefix: str = "",
        popen_fn=None,
        run_fn=None,
        proc_root: Path = Path("/proc"),
    ):
        self.textractor_dir = textractor_dir
        self.wine_prefix = wine_prefix
        self._popen = popen_fn or subprocess.Popen
        self._run = run_fn or subprocess.run
        self._proc_root = proc_root
        self._proc = None
        self._reader: threading.Thread | None = None
        self._stop_ev = threading.Event()
        self._win_pid: int = 0
        self._status = HookStatus(backend=self.name)
        self._on_text = None
        self._console_lines: list[tuple[int, str]] = []
        self._console_seq: int = 0
        self._lock = threading.Lock()

    def _binaries(self) -> dict[str, str]:
        return discover_wine_engines(textractor_dir=self.textractor_dir)["textractor"]

    def available(self) -> bool:
        if self._popen is not subprocess.Popen:
            return True
        bins = self._binaries()
        has_cli = bool(bins.get("cli32") or bins.get("cli64"))
        has_wine = bool(shutil.which("wine") or shutil.which("wine64"))
        return has_cli and has_wine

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

    def _resolve_wine_pid(self, proc: ProcessInfo) -> int:
        """Query the Wine prefix's tasklist to map Linux PID -> Windows PID."""
        try:
            argv, env = build_in_prefix_command(
                proc, "cmd.exe", ["/c", "tasklist", "/FO", "CSV", "/NH"],
                wine_prefix_override=self.wine_prefix,
            )
            res = self._run(
                argv, env=env, capture_output=True, text=True, timeout=5, check=False
            )
            if res.returncode == 0 and res.stdout:
                win_pid = _parse_tasklist_csv(res.stdout, proc.name)
                if win_pid:
                    return win_pid
        except Exception:
            pass
        return proc.pid

    def attach(self, pid_or_name: int | str, on_text) -> HookStatus:
        self.detach()
        proc_info = self._resolve_target(pid_or_name)
        bins = self._binaries()
        cli_exe = bins.get("cli64") if proc_info.arch == 64 else bins.get("cli32")
        if not cli_exe and self._popen is not subprocess.Popen:
            cli_exe = "TextractorCLI.exe"
        if not cli_exe:
            arch_dir = "x64" if proc_info.arch == 64 else "x86"
            raise RuntimeError(
                f"TextractorCLI ({proc_info.arch}-bit) not found. "
                f"Place {arch_dir}/TextractorCLI.exe in ~/.local/share/crescent/hook-engines/textractor/ "
                "or set Textractor directory in Settings → Advanced."
            )

        self._win_pid = self._resolve_wine_pid(proc_info)
        argv, env = build_in_prefix_command(
            proc_info, cli_exe, [], wine_prefix_override=self.wine_prefix
        )
        self._stop_ev.clear()
        self._on_text = on_text
        self._console_lines.clear()
        self._proc = self._popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        self._reader = threading.Thread(
            target=self._read_loop, name="crescent-textractor-cli", daemon=True
        )
        self._reader.start()
        self._send(f"attach -P{self._win_pid}")
        self._status = HookStatus(
            attached=True,
            process=proc_info.name,
            pid=proc_info.pid,
            detail=f"TextractorCLI ({proc_info.arch}-bit, winpid={self._win_pid})",
            backend=self.name,
            kind=proc_info.kind,
        )
        return self._status

    def _send(self, cmd: str) -> bool:
        p = self._proc
        if p is None or p.stdin is None:
            return False
        try:
            payload = (cmd.strip() + "\n").encode("utf-8")
            with self._lock:
                p.stdin.write(payload)
                p.stdin.flush()
            return True
        except Exception:
            return False

    def _read_loop(self) -> None:
        p = self._proc
        if p is None or p.stdout is None:
            return
        utf16_mode = False
        buf = bytearray()

        def _dispatch_raw(raw: bytes) -> None:
            line = decode_textractor_chunk(raw)
            for sub in line.splitlines():
                ev = parse_textractor_line(sub)
                if ev is not None:
                    cb = self._on_text
                    if cb is not None:
                        try:
                            cb(ev)
                        except Exception:
                            pass
                elif sub.strip():
                    with self._lock:
                        self._console_seq += 1
                        self._console_lines.append((self._console_seq, sub.strip()))
                        del self._console_lines[:-100]

        read_fn = getattr(p.stdout, "read1", None) or p.stdout.read
        while not self._stop_ev.is_set():
            try:
                chunk = read_fn(4096)
            except Exception:
                break
            if not chunk:
                break
            buf.extend(chunk)
            if not utf16_mode and (
                buf.startswith(b"\xff\xfe")
                or (len(buf) >= 4 and buf[1::2].count(0) > len(buf) // 6)
            ):
                utf16_mode = True
                if buf.startswith(b"\xff\xfe"):
                    del buf[:2]
            if utf16_mode:
                # Split only on 2-byte-aligned UTF-16LE '\n' (b'\x0a\x00') so CJK
                # chars with low byte 0x0A (e.g. 上 U+4E0A, 《 U+300A) are never split.
                while True:
                    nl_pos = -1
                    for i in range(0, len(buf) - 1, 2):
                        if buf[i] == 0x0A and buf[i + 1] == 0x00:
                            nl_pos = i
                            break
                    if nl_pos < 0:
                        break
                    raw_line = bytes(buf[: nl_pos + 2])
                    del buf[: nl_pos + 2]
                    _dispatch_raw(raw_line)
            else:
                while True:
                    nl_pos = buf.find(b"\n")
                    if nl_pos < 0:
                        break
                    raw_line = bytes(buf[: nl_pos + 1])
                    del buf[: nl_pos + 1]
                    _dispatch_raw(raw_line)
        if buf:
            _dispatch_raw(bytes(buf))

    def insert_hook_code(self, code: str) -> bool:
        ok, err = validate_hook_code(code)
        if not ok:
            raise ValueError(err)
        if not self._status.attached or not self._win_pid:
            return False
        clean = code.strip().removeprefix("/")
        return self._send(f"{clean} -P{self._win_pid}")

    def search_hooks(self, query: str, timeout_s: float = 5.0) -> list[dict]:
        q = (query or "").replace("\r", " ").replace("\n", " ").replace("\x00", "").strip()
        if not q or not self._status.attached or not self._win_pid:
            return []
        with self._lock:
            start_seq = self._console_seq
        self._send(f"find -P{self._win_pid} {q}")
        deadline = time.monotonic() + max(0.2, min(15.0, float(timeout_s)))
        hits: list[dict] = []
        seen: set[str] = set()
        while time.monotonic() < deadline and not self._stop_ev.is_set():
            time.sleep(0.1)
            with self._lock:
                new_lines = [ln for seq, ln in self._console_lines if seq > start_seq]
            for ln in new_lines:
                m = re.search(r"([HR][A-Za-z0-9#*:\-+]+@[0-9A-Fa-f:+!._-]+)", ln)
                if m and m.group(1) not in seen:
                    seen.add(m.group(1))
                    hits.append({"hook_code": m.group(1), "preview": ln[:120]})
            if hits:
                break
        return hits

    def detach(self) -> None:
        self._stop_ev.set()
        p = self._proc
        self._proc = None
        if p is not None:
            try:
                if self._win_pid and p.stdin is not None:
                    p.stdin.write(f"detach -P{self._win_pid}\n".encode())
                    p.stdin.flush()
                    p.stdin.close()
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
