"""Piper voice manager operations for the background worker."""
from __future__ import annotations

from threading import Event, Lock

from .helpers import run_on_dedicated_thread


def piper_snapshot() -> dict:
    try:
        from ...tts import voices as voices_mod
        return dict(voices_mod.piper_manager_snapshot())
    except Exception as exc:
        return {
            "available": False,
            "installed": False,
            "status": "error",
            "error": str(exc)[:300] or "Piper voice manager failed",
            "voices": [],
            "installed_voices": [],
            "managed_dir": "",
            "cache_dir": "",
            "base_url": "",
        }


def piper_busy_snapshot(message: str) -> dict:
    return {
        "available": True,
        "installed": True,
        "status": "busy",
        "busy": True,
        "error": message,
        "voices": [],
        "installed_voices": [],
        "managed_dir": "",
        "cache_dir": "",
        "base_url": "",
    }


class PiperManager:
    """Serialize Piper model operations and emit progress/completion signals."""

    def __init__(self, *, emit_list, emit_progress, emit_download,
                 emit_import, emit_remove):
        self._lock = Lock()
        self._active: dict | None = None
        self._emit_list = emit_list
        self._emit_progress = emit_progress
        self._emit_download = emit_download
        self._emit_import = emit_import
        self._emit_remove = emit_remove

    def list(self, request_id: int) -> None:
        """List installed/managed Piper voice models off the UI thread."""
        with self._lock:
            busy = self._active is not None
        if busy:
            self._emit_list(
                request_id,
                piper_busy_snapshot(
                    "Another Piper voice operation is already running"),
            )
            return

        def run():
            try:
                self._emit_list(int(request_id), piper_snapshot())
            except Exception:
                pass

        run_on_dedicated_thread(run, f"crescent-piper-list-{request_id}")

    def start_operation(self, kind: str, request_id: int, runner) -> None:
        signals = {
            "download": self._emit_download,
            "import": self._emit_import,
            "remove": self._emit_remove,
        }
        ready_signal = signals.get(kind, self._emit_download)
        with self._lock:
            if self._active is not None:
                busy = True
                cancel = None
            else:
                busy = False
                cancel = Event()
                self._active = {
                    "id": int(request_id),
                    "kind": kind,
                    "cancel": cancel,
                }
        if busy:
            message = "Another Piper voice operation is already running"
            ready_signal(
                int(request_id), False, message,
                piper_busy_snapshot(message))
            return

        def progress(fraction, message) -> None:
            if cancel.is_set():
                return
            with self._lock:
                active = self._active
                if active is None or active.get("id") != int(request_id):
                    return
            try:
                self._emit_progress(
                    int(request_id),
                    max(0.0, min(1.0, float(fraction))),
                    str(message),
                )
            except Exception:
                pass

        def run() -> None:
            try:
                ok, message = runner(cancel, progress)
            except Exception as exc:
                try:
                    from ...tts import voices as voices_mod
                    cancelled_cls = (
                        getattr(voices_mod, "PiperCancelled", None)
                        or getattr(voices_mod, "PiperVoiceCancelled", None)
                    )
                except Exception:
                    cancelled_cls = None
                if isinstance(cancelled_cls, type) and isinstance(exc, cancelled_cls):
                    ok = False
                    message = str(exc) or "Piper voice operation cancelled"
                else:
                    ok = False
                    message = (
                        str(exc).strip()[:300]
                        or "Piper voice operation failed")
            snapshot = piper_snapshot()
            with self._lock:
                active = self._active
                if active is not None and active.get("id") == int(request_id):
                    self._active = None
            try:
                ready_signal(
                    int(request_id), bool(ok), str(message), snapshot)
            except Exception:
                pass

        # Downloads/imports must never block the pipeline QThread.
        run_on_dedicated_thread(
            run, f"crescent-piper-{kind}-{request_id}")

    def download(self, request_id: int, voice_id: str, source: str = "") -> None:
        """Download a Piper voice on demand."""
        raw_source = str(source or "").strip()

        def runner(cancel, progress):
            from ...tts import voices as voices_mod
            if cancel.is_set():
                raise voices_mod.PiperCancelled(
                    "Piper voice download cancelled")
            url = ""
            base_url = ""
            local_source = ""
            if raw_source.startswith(("http://", "https://")):
                if raw_source.endswith((".onnx", ".onnx.json")):
                    url = raw_source
                else:
                    base_url = raw_source
            elif raw_source:
                local_source = raw_source
            info = voices_mod.download_piper_voice(
                voice_id,
                url=url,
                source=local_source,
                base_url=base_url,
                progress=progress,
                cancel=cancel,
            )
            info = info if isinstance(info, dict) else {}
            label = str(info.get("name") or info.get("id") or voice_id)
            return True, f"Downloaded Piper voice {label}"

        self.start_operation("download", request_id, runner)

    def import_voice(self, request_id: int, path: str,
                     voice_id: str = "") -> None:
        """Import a local Piper .onnx model into the managed folder."""
        def runner(cancel, progress):
            from ...tts import voices as voices_mod
            if cancel.is_set():
                raise voices_mod.PiperCancelled(
                    "Piper voice import cancelled")
            info = voices_mod.import_piper_voice(
                path,
                voice_id=str(voice_id or ""),
                progress=progress,
                cancel=cancel,
            )
            info = info if isinstance(info, dict) else {}
            label = str(info.get("name") or info.get("id") or voice_id
                        or "voice")
            return True, f"Imported Piper voice {label}"

        self.start_operation("import", request_id, runner)

    def remove(self, request_id: int, voice_id: str) -> None:
        """Delete a managed Piper voice model and its config."""
        def runner(cancel, progress):
            from ...tts import voices as voices_mod
            if cancel.is_set():
                raise voices_mod.PiperCancelled(
                    "Piper voice operation cancelled")
            info = voices_mod.remove_piper_voice(voice_id)
            info = info if isinstance(info, dict) else {}
            label = str(info.get("id") or voice_id or "voice")
            return True, f"Removed Piper voice {label}"

        self.start_operation("remove", request_id, runner)

    def cancel(self) -> None:
        with self._lock:
            active = self._active
        if active is not None:
            try:
                active["cancel"].set()
            except Exception:
                pass
