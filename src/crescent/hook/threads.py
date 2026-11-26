"""Textractor-style hook thread registry and per-thread fragment coalescer.

Groups incoming HookEvents by (pid, address, ctx, ctx2, name), buffers rapid
character/typewriter fragments over a short flush window (Luna's text delay),
supports single/multi-thread selection, and computes stable PID-independent
thread signatures so game profiles remember the chosen dialogue thread.
"""
from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass

from .base import HookEvent, HookThread


def compute_thread_id(pid: int, address: str, ctx: int, ctx2: int, name: str) -> str:
    raw = f"{int(pid)}|{address or ''}|{int(ctx):x}|{int(ctx2):x}|{name or ''}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def compute_signature(name: str, hook_code: str, ctx: int, ctx2: int) -> str:
    label = (name or "hook").strip()
    if hook_code:
        return f"{label}|{hook_code.strip()}|{int(ctx):x}|{int(ctx2):x}"
    return f"{label}|{int(ctx):x}|{int(ctx2):x}"


def _preview(text: str, limit: int = 100) -> str:
    single = " ".join((text or "").splitlines()).strip()
    if len(single) <= limit:
        return single
    return single[: limit - 1] + "…"


def _merge_fragment(existing: str, incoming: str, fragment: bool) -> str:
    if not existing:
        return incoming[:2000]
    if not incoming:
        return existing
    if fragment:
        return (existing + incoming)[-2000:]
    if incoming == existing:
        return existing
    # Progressive typewriter: "あ" -> "あり" -> "ありがとう"
    if incoming.startswith(existing):
        return incoming[:2000]
    if existing.endswith(incoming) and len(incoming) > 1:
        return existing
    # Single/two-character burst emissions without explicit fragment flag
    if len(existing) <= 2 and len(incoming) <= 2:
        return (existing + incoming)[-2000:]
    return (existing + "\n" + incoming)[-2000:]


@dataclass
class _PendingBuffer:
    text: str
    deadline: float
    fragment: bool


class ThreadRegistry:
    """Thread table + debounce coalescer for Textractor/LunaHook streams."""

    def __init__(
        self,
        *,
        flush_ms: int = 120,
        max_threads: int = 256,
        auto_select_first: bool = True,
        on_thread_update=None,
        on_selected_line=None,
    ):
        self._flush_ms = max(0, min(2000, int(flush_ms)))
        self._max_threads = max(16, int(max_threads))
        self._auto_select_first = bool(auto_select_first)
        self._on_thread_update = on_thread_update
        self._on_selected_line = on_selected_line

        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._threads: dict[str, HookThread] = {}
        self._pending: dict[str, _PendingBuffer] = {}
        self._saved_signatures: set[str] = set()
        self._manual_selection = False
        self._closed = False
        self._worker: threading.Thread | None = None

    def set_callbacks(self, *, on_thread_update=None, on_selected_line=None) -> None:
        with self._lock:
            if on_thread_update is not None:
                self._on_thread_update = on_thread_update
            if on_selected_line is not None:
                self._on_selected_line = on_selected_line

    def set_flush_ms(self, flush_ms: int) -> None:
        with self._lock:
            self._flush_ms = max(0, min(2000, int(flush_ms)))
            self._cv.notify_all()

    def set_saved_signatures(self, signatures: list[str] | tuple[str, ...]) -> None:
        sigs = {str(s).strip() for s in (signatures or []) if str(s).strip()}
        updates: list[HookThread] = []
        with self._lock:
            self._saved_signatures = sigs
            if sigs:
                matched = False
                for t in self._threads.values():
                    want = t.signature in sigs
                    if want:
                        matched = True
                    if t.selected != want:
                        t.selected = want
                        updates.append(self._copy_thread(t))
                if matched:
                    self._manual_selection = True
        for t in updates:
            self._emit_thread_update(t)

    def _copy_thread(self, t: HookThread) -> HookThread:
        return HookThread(
            thread_id=t.thread_id,
            pid=t.pid,
            name=t.name,
            hook_code=t.hook_code,
            address=t.address,
            ctx=t.ctx,
            ctx2=t.ctx2,
            signature=t.signature,
            selected=t.selected,
            last_text=t.last_text,
            preview=t.preview,
            count=t.count,
            last_time=t.last_time,
            backend=t.backend,
        )

    def _ensure_worker_locked(self) -> None:
        if self._closed or self._worker is not None:
            return
        self._worker = threading.Thread(
            target=self._flush_loop,
            name="crescent-hook-coalescer",
            daemon=True,
        )
        self._worker.start()

    def _evict_if_needed_locked(self) -> None:
        while len(self._threads) > self._max_threads:
            candidates = [t for t in self._threads.values() if not t.selected]
            if not candidates:
                candidates = list(self._threads.values())
            victim = min(candidates, key=lambda t: t.last_time)
            self._threads.pop(victim.thread_id, None)
            self._pending.pop(victim.thread_id, None)

    def offer(self, ev: HookEvent, *, backend: str = "") -> HookThread:
        text = str(ev.text or "")
        name = (ev.thread_name or ev.info or "hook").strip()
        tid = (ev.thread_id or "").strip() or compute_thread_id(
            ev.pid, ev.address, ev.ctx, ev.ctx2, name
        )
        sig = compute_signature(name, ev.hook_code, ev.ctx, ev.ctx2)
        now_wall = float(ev.t or time.time())
        immediate_commit: tuple[HookThread, str] | None = None

        with self._lock:
            thread = self._threads.get(tid)
            if thread is None:
                selected = sig in self._saved_signatures or (
                    self._auto_select_first
                    and not self._saved_signatures
                    and not self._manual_selection
                    and not any(t.selected for t in self._threads.values())
                )
                thread = HookThread(
                    thread_id=tid,
                    pid=int(ev.pid or 0),
                    name=name,
                    hook_code=str(ev.hook_code or ""),
                    address=str(ev.address or ""),
                    ctx=int(ev.ctx or 0),
                    ctx2=int(ev.ctx2 or 0),
                    signature=sig,
                    selected=selected,
                    last_time=now_wall,
                    backend=str(backend or ""),
                )
                self._threads[tid] = thread
                self._evict_if_needed_locked()
            else:
                if backend and not thread.backend:
                    thread.backend = str(backend)
                if ev.hook_code and not thread.hook_code:
                    thread.hook_code = str(ev.hook_code)

            if self._flush_ms <= 0 and not ev.fragment:
                pending = self._pending.pop(tid, None)
                merged = _merge_fragment(pending.text, text, False) if pending else text
                merged = merged.strip()
                if merged:
                    thread.last_text = merged
                    thread.preview = _preview(merged)
                    thread.count += 1
                    thread.last_time = now_wall
                    immediate_commit = (self._copy_thread(thread), merged)
            else:
                deadline = time.monotonic() + (self._flush_ms / 1000.0)
                pending = self._pending.get(tid)
                merged = (
                    _merge_fragment(pending.text, text, ev.fragment)
                    if pending is not None
                    else text
                )
                self._pending[tid] = _PendingBuffer(
                    text=merged,
                    deadline=deadline,
                    fragment=bool(ev.fragment),
                )
                self._ensure_worker_locked()
                self._cv.notify_all()
            snapshot = self._copy_thread(thread)

        if immediate_commit is not None:
            t_snap, committed_text = immediate_commit
            self._emit_thread_update(t_snap)
            if t_snap.selected:
                self._emit_selected_line(t_snap, committed_text)
        return snapshot

    def register_thread(
        self,
        *,
        thread_id: str,
        name: str,
        pid: int = 0,
        address: str = "",
        hook_code: str = "",
        ctx: int = 0,
        ctx2: int = 0,
        backend: str = "",
    ) -> HookThread:
        """Create/update thread metadata before it has emitted text."""
        tid = (thread_id or "").strip() or compute_thread_id(pid, address, ctx, ctx2, name)
        sig = compute_signature(name, hook_code, ctx, ctx2)
        with self._lock:
            t = self._threads.get(tid)
            if t is None:
                selected = sig in self._saved_signatures
                t = HookThread(
                    thread_id=tid,
                    pid=int(pid),
                    name=(name or "hook").strip(),
                    hook_code=hook_code,
                    address=address,
                    ctx=int(ctx),
                    ctx2=int(ctx2),
                    signature=sig,
                    selected=selected,
                    last_time=time.time(),
                    backend=backend,
                )
                self._threads[tid] = t
                self._evict_if_needed_locked()
            snap = self._copy_thread(t)
        self._emit_thread_update(snap)
        return snap

    def remove_thread(self, thread_id: str) -> bool:
        with self._lock:
            self._pending.pop(thread_id, None)
            removed = self._threads.pop(thread_id, None) is not None
        return removed

    def flush_now(self) -> list[tuple[HookThread, str]]:
        """Synchronously commit all pending buffers."""
        committed: list[tuple[HookThread, str]] = []
        now_wall = time.time()
        with self._lock:
            items = list(self._pending.items())
            self._pending.clear()
            for tid, buf in items:
                text = (buf.text or "").strip()
                t = self._threads.get(tid)
                if t is None or not text:
                    continue
                t.last_text = text
                t.preview = _preview(text)
                t.count += 1
                t.last_time = now_wall
                committed.append((self._copy_thread(t), text))
        for t_snap, text in committed:
            self._emit_thread_update(t_snap)
            if t_snap.selected:
                self._emit_selected_line(t_snap, text)
        return committed

    def _flush_loop(self) -> None:
        while True:
            committed: list[tuple[HookThread, str]] = []
            with self._lock:
                while not self._closed and not self._pending:
                    self._cv.wait()
                if self._closed:
                    return
                now = time.monotonic()
                due = [tid for tid, buf in self._pending.items() if buf.deadline <= now]
                if not due:
                    next_deadline = min(buf.deadline for buf in self._pending.values())
                    wait_s = max(0.005, next_deadline - now)
                    self._cv.wait(timeout=wait_s)
                    continue
                now_wall = time.time()
                for tid in due:
                    buf = self._pending.pop(tid, None)
                    if buf is None:
                        continue
                    text = (buf.text or "").strip()
                    t = self._threads.get(tid)
                    if t is None or not text:
                        continue
                    t.last_text = text
                    t.preview = _preview(text)
                    t.count += 1
                    t.last_time = now_wall
                    committed.append((self._copy_thread(t), text))
            for t_snap, text in committed:
                self._emit_thread_update(t_snap)
                if t_snap.selected:
                    self._emit_selected_line(t_snap, text)

    def _emit_thread_update(self, thread: HookThread) -> None:
        cb = self._on_thread_update
        if cb is not None:
            try:
                cb(thread)
            except Exception:
                pass

    def _emit_selected_line(self, thread: HookThread, text: str) -> None:
        cb = self._on_selected_line
        if cb is not None:
            try:
                cb(thread, text)
            except Exception:
                pass

    def select(self, thread_id: str, multi: bool = False) -> list[HookThread]:
        updates: list[HookThread] = []
        with self._lock:
            if thread_id not in self._threads:
                return [self._copy_thread(t) for t in self._threads.values()]
            self._manual_selection = True
            if multi:
                t = self._threads[thread_id]
                t.selected = not t.selected
                updates.append(self._copy_thread(t))
            else:
                for tid, t in self._threads.items():
                    want = tid == thread_id
                    if t.selected != want:
                        t.selected = want
                        updates.append(self._copy_thread(t))
            snapshot = self._sorted_threads_locked()
        for t in updates:
            self._emit_thread_update(t)
        return snapshot

    def clear_selection(self) -> None:
        updates: list[HookThread] = []
        with self._lock:
            self._manual_selection = True
            for t in self._threads.values():
                if t.selected:
                    t.selected = False
                    updates.append(self._copy_thread(t))
        for t in updates:
            self._emit_thread_update(t)

    def _sorted_threads_locked(self) -> list[HookThread]:
        items = [self._copy_thread(t) for t in self._threads.values()]
        items.sort(key=lambda t: (not t.selected, -t.last_time, t.name))
        return items

    def threads(self) -> list[HookThread]:
        with self._lock:
            return self._sorted_threads_locked()

    def selected_threads(self) -> list[HookThread]:
        with self._lock:
            return [self._copy_thread(t) for t in self._threads.values() if t.selected]

    def selected_signatures(self) -> list[str]:
        with self._lock:
            return [t.signature for t in self._threads.values() if t.selected and t.signature]

    def clear(self) -> None:
        with self._lock:
            self._threads.clear()
            self._pending.clear()
            self._manual_selection = False
            self._closed = False

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._pending.clear()
            self._cv.notify_all()
            worker = self._worker
            self._worker = None
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=1.0)
