"""TTS voice discovery and speech playback operations for the worker."""
from __future__ import annotations

from threading import Event, Lock

from .helpers import run_on_dedicated_thread


def list_tts_voices(request_id: int, engine: str, emit_ready) -> None:
    """Return discovered TTS voices and engine availability."""
    def run():
        try:
            from ...tts import voices as voices_mod
            snapshot = dict(voices_mod.voice_snapshot(str(engine or "")))
        except Exception as exc:
            snapshot = {
                "voices": [],
                "engines": [],
                "available_engines": [],
                "optional": {},
                "errors": {},
                "error": str(exc)[:300],
            }
        try:
            emit_ready(int(request_id), snapshot)
        except Exception:
            pass

    run_on_dedicated_thread(run, f"crescent-tts-voices-{request_id}")


class TtsSpeaker:
    """Single active speech request with cancellation on replacement/stop."""

    def __init__(self, *, emit_ready):
        self._lock = Lock()
        self._active: dict | None = None
        self._emit_ready = emit_ready

    def speak(self, request_id: int, text: str, options) -> None:
        """Speak on a dedicated daemon thread so capture/OCR stay responsive."""
        opts = dict(options or {}) if isinstance(options, dict) else {}
        cancel = Event()
        with self._lock:
            previous = self._active
            self._active = {
                "id": int(request_id),
                "cancel": cancel,
            }
        if previous is not None:
            try:
                previous["cancel"].set()
            except Exception:
                pass
            try:
                from ...tts.speak import stop as stop_speech
                stop_speech()
            except Exception:
                pass

        engine = str(opts.get("engine", "auto") or "auto")
        voice = str(opts.get("voice", "") or "")
        try:
            rate = int(opts.get("rate", 175) or 175)
        except (TypeError, ValueError):
            rate = 175
        duck = bool(opts.get("duck", False))
        try:
            duck_volume = int(opts.get("duck_volume", 30) or 30)
        except (TypeError, ValueError):
            duck_volume = 30

        def run():
            ok = False
            used_engine = ""
            error = ""
            try:
                from ...tts.speak import speak_with_result
                result = speak_with_result(
                    str(text or ""),
                    engine=engine,
                    voice=voice,
                    rate=rate,
                    duck=duck,
                    duck_volume=duck_volume,
                    cancel=cancel,
                )
                ok = bool(result.ok)
                used_engine = str(result.engine or "")
                error = str(result.error or "")
            except Exception as exc:
                error = (
                    f"Speech failed: {str(exc).strip() or type(exc).__name__}")
            with self._lock:
                active = self._active
                if active is not None and active.get("id") == int(request_id):
                    self._active = None
            try:
                self._emit_ready(
                    int(request_id), bool(ok), str(used_engine), str(error))
            except Exception:
                pass

        run_on_dedicated_thread(run, f"crescent-tts-speak-{request_id}")

    def cancel(self) -> None:
        """Cancel the active speech request and terminate its subprocess."""
        with self._lock:
            active = self._active
        if active is not None:
            try:
                active["cancel"].set()
            except Exception:
                pass
        try:
            from ...tts.speak import stop as stop_speech
            stop_speech()
        except Exception:
            pass
