"""Argos offline model manager operations for the background worker."""
from __future__ import annotations

from threading import Event, Lock

from .helpers import run_on_dedicated_thread


def argos_module():
    from ...translate import argos as argos_mod
    return argos_mod


def argos_snapshot() -> dict:
    try:
        return dict(argos_module().manager_snapshot())
    except Exception as exc:
        return {
            "available": False,
            "installed": False,
            "status": "error",
            "error": str(exc)[:300],
            "installed_pairs": [],
            "installed_packages": [],
        }


def argos_busy_snapshot(message: str) -> dict:
    return {
        "available": True,
        "installed": True,
        "status": "busy",
        "busy": True,
        "error": message,
        "installed_pairs": [],
        "installed_packages": [],
    }


class ArgosManager:
    """Serialize Argos model operations and emit progress/completion signals."""

    def __init__(self, *, emit_list, emit_progress, emit_install, emit_remove):
        self.lock = Lock()
        self.active: dict | None = None
        self._emit_list = emit_list
        self._emit_progress = emit_progress
        self._emit_install = emit_install
        self._emit_remove = emit_remove

    def list(self, request_id: int) -> None:
        """List installed Argos language packages off the GUI thread."""
        with self.lock:
            busy = self.active is not None
        if busy:
            self._emit_list(
                request_id,
                argos_busy_snapshot(
                    "Another Argos model operation is already running"),
            )
            return
        self._emit_list(request_id, argos_snapshot())

    def install(self, request_id: int, from_code: str, to_code: str) -> None:
        """Download and install one Argos language package off the UI thread."""
        def runner(cancel, progress):
            argos_mod = argos_module()
            info = argos_mod.install_language_package(
                from_code, to_code, progress=progress, cancel=cancel)
            label = str((info or {}).get("label") or f"{from_code} → {to_code}")
            return True, f"Installed Argos {label}"
        self.start_operation("install", request_id, runner)

    def remove(self, request_id: int, from_code: str, to_code: str) -> None:
        """Remove one installed Argos language package off the UI thread."""
        def runner(cancel, progress):
            argos_mod = argos_module()
            if cancel.is_set():
                raise argos_mod.ArgosCancelled("Argos model operation cancelled")
            info = argos_mod.remove_language_package(from_code, to_code)
            label = str((info or {}).get("label") or f"{from_code} → {to_code}")
            return True, f"Removed Argos {label}"
        self.start_operation("remove", request_id, runner)

    def start_operation(self, kind: str, request_id: int, runner) -> None:
        with self.lock:
            if self.active is not None:
                busy = True
                cancel = None
            else:
                busy = False
                cancel = Event()
                self.active = {
                    "id": request_id, "kind": kind, "cancel": cancel,
                }
        if busy:
            message = "Another Argos model operation is already running"
            snapshot = argos_busy_snapshot(message)
            if kind == "install":
                self._emit_install(request_id, False, message, snapshot)
            else:
                self._emit_remove(request_id, False, message, snapshot)
            return

        def progress(fraction, message) -> None:
            if cancel.is_set():
                return
            with self.lock:
                active = self.active
                if active is None or active.get("id") != request_id:
                    return
            try:
                self._emit_progress(
                    request_id, max(0.0, min(1.0, float(fraction))), str(message))
            except Exception:
                pass

        def run() -> None:
            try:
                ok, message = runner(cancel, progress)
            except Exception as exc:
                argos_mod = argos_module()
                cancelled_cls = getattr(argos_mod, "ArgosCancelled", None)
                if isinstance(cancelled_cls, type) and isinstance(exc, cancelled_cls):
                    ok = False
                    message = str(exc) or "Argos model operation cancelled"
                else:
                    ok = False
                    message = str(exc)[:300] or "Argos model operation failed"
            snapshot = argos_snapshot()
            with self.lock:
                active = self.active
                if active is not None and active.get("id") == request_id:
                    self.active = None
            if kind == "install":
                self._emit_install(
                    request_id, bool(ok), str(message), snapshot)
            else:
                self._emit_remove(
                    request_id, bool(ok), str(message), snapshot)

        # Model downloads/installs run on their own daemon thread so they
        # never block the pipeline's worker thread or delay cancellation.
        # Without a Qt application run synchronously
        # so signals are delivered immediately on the calling thread.
        run_on_dedicated_thread(
            run, f"crescent-argos-{kind}-{request_id}")

    def cancel(self) -> None:
        """Thread-safe cancellation hook used by controller shutdown."""
        with self.lock:
            active = self.active
        if active is not None:
            try:
                active["cancel"].set()
            except Exception:
                pass
