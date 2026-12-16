"""Qt-free TTS/Piper voice-manager state machine for the UI controller.

The controller injects callables for configuration reads, worker request
emits, Qt signal notifications, report refreshes, and coalesced progress
scheduling so this module stays independent of Qt and UI code.
"""
from __future__ import annotations

import os

from ..i18n import tr


class TtsState:
    """Owns TTS playback state, voice discovery, and Piper voice management."""

    def __init__(
        self,
        *,
        get_cfg,
        get_last_src,
        get_last_dst,
        is_shutdown,
        toast,
        tts_changed,
        piper_changed,
        schedule_piper_changed,
        cancel_piper_changed,
        emit_speak,
        emit_stop,
        emit_voices,
        emit_piper_list,
        emit_piper_download,
        emit_piper_import,
        emit_piper_remove,
        emit_piper_cancel,
        refresh_report,
    ) -> None:
        self._get_cfg = get_cfg
        self._get_last_src = get_last_src
        self._get_last_dst = get_last_dst
        self._is_shutdown = is_shutdown
        self._toast = toast
        self._tts_changed = tts_changed
        self._piper_changed = piper_changed
        self._schedule_piper_changed = schedule_piper_changed
        self._cancel_piper_changed = cancel_piper_changed
        self._emit_speak = emit_speak
        self._emit_stop = emit_stop
        self._emit_voices = emit_voices
        self._emit_piper_list = emit_piper_list
        self._emit_piper_download = emit_piper_download
        self._emit_piper_import = emit_piper_import
        self._emit_piper_remove = emit_piper_remove
        self._emit_piper_cancel = emit_piper_cancel
        self._refresh_report = refresh_report

        try:
            from . import voices as voices_mod
            diag = voices_mod.engine_diagnostics()
            piper_available = voices_mod.piper_available()
            piper_managed_dir = str(voices_mod.piper_voices_dir())
            piper_base_url = (
                os.environ.get("CRESCENT_PIPER_BASE_URL") or ""
            ).strip() or getattr(
                voices_mod, "DEFAULT_PIPER_BASE_URL", "")
        except Exception:
            diag = {"engines": [], "available_engines": [], "optional": {}}
            piper_available = False
            piper_managed_dir = ""
            piper_base_url = ""

        self.voices: list[dict] = []
        self.engines = [str(e) for e in (diag.get("engines") or [])]
        self.available_engines = [
            str(e) for e in (diag.get("available_engines") or [])]
        self.optional = dict(diag.get("optional") or {})
        self.speaking = False
        self.error = ""
        self.voices_req_id = 0
        self.speak_req_id = 0

        self.piper_voices: list[dict] = []
        self.piper_available = bool(piper_available)
        self.piper_busy = False
        self.piper_operation = ""
        self.piper_progress = 0.0
        self.piper_stage = ""
        self.piper_error = ""
        self.piper_status = "unknown"
        self.piper_managed_dir = str(piper_managed_dir or "")
        self.piper_cache_dir = ""
        self.piper_base_url = str(piper_base_url or "")
        self.piper_list_id = 0
        self.piper_download_id = 0
        self.piper_import_id = 0
        self.piper_remove_id = 0

    # -- derived state ---------------------------------------------------
    def target(self) -> str:
        return str(
            getattr(self._get_cfg(), "tts_target", "translation")
            or "translation").lower()

    def voices_snapshot(self) -> list[dict]:
        return [dict(v) for v in self.voices if isinstance(v, dict)]

    def engines_snapshot(self) -> list[str]:
        return list(self.engines)

    def available_engines_snapshot(self) -> list[str]:
        return list(self.available_engines)

    def engine_status_snapshot(self) -> dict:
        return dict(self.optional)

    def status_summary(self) -> str:
        parts: list[str] = []
        local = self.engines or []
        parts.append(tr("Local: ", "AppController") + (
            ", ".join(local) if local else tr("none detected", "AppController")))
        optional = self.optional or {}
        for key, label in (("piper", "Piper"), ("edge-tts", "edge-tts")):
            info = optional.get(key)
            if isinstance(info, dict):
                if info.get("available"):
                    parts.append(tr("{label}: available", "AppController").format(
                        label=label))
                else:
                    parts.append(tr("{label}: {error}", "AppController").format(
                        label=label,
                        error=info.get("error") or tr(
                            "not installed", "AppController")))
            else:
                try:
                    from . import voices as _voices_mod
                    if key == "piper":
                        ok = bool(_voices_mod.piper_available())
                        err = "" if ok else _voices_mod.PIPER_MISSING_MESSAGE
                    else:
                        ok = bool(_voices_mod.edge_tts_available())
                        err = "" if ok else _voices_mod.MISSING_EDGE_TTS_MESSAGE
                except Exception:
                    ok, err = False, ""
                parts.append(tr("{label}: ", "AppController").format(label=label) + (
                    tr("available", "AppController")
                    if ok else (err or tr("not installed", "AppController"))))
        return " · ".join(parts)

    def piper_voices_snapshot(self) -> list[dict]:
        return [dict(v) for v in self.piper_voices if isinstance(v, dict)]

    # -- capabilities / diagnostics -------------------------------------
    def capability_inputs(self) -> dict:
        optional = dict(self.optional or {})
        return {
            "tts_engines": list(self.engines),
            "tts_available_engines": list(self.available_engines),
            "tts_optional": optional,
            "piper_available": bool(self.piper_available),
            "edge_available": bool(
                "edge-tts" in (self.available_engines or [])),
            "piper_hint": str(
                (optional.get("piper") or {}).get("error") or ""),
            "edge_hint": str(
                (optional.get("edge-tts") or {}).get("error") or ""),
        }

    def apply_capability_data(self, data: dict) -> None:
        if "tts_engines" in data:
            self.engines = list(data.get("tts_engines") or [])
            self.available_engines = list(
                data.get("tts_available_engines") or [])
            self.optional = dict(data.get("tts_optional") or {})
            self.piper_available = bool(data.get("piper_available"))

    def report_line(self) -> str:
        engines = list(self.engines or [])
        optional = self.optional or {}
        piper_ok = bool((optional.get("piper") or {}).get("available"))
        edge_ok = bool((optional.get("edge-tts") or {}).get("available"))
        return (
            "TTS: engines=" + (", ".join(engines) or "none")
            + f", piper={'ready' if piper_ok else 'missing'}"
            + f", edge-tts={'ready' if edge_ok else 'missing'}"
            + f", voices={len(self.voices)}"
            + f", piper_voices={len(self.piper_voices)}"
        )

    # -- TTS commands ----------------------------------------------------
    def refresh_tts_voices(self) -> None:
        if self._is_shutdown():
            return
        self.voices_req_id += 1
        self._emit_voices(self.voices_req_id, "")
        self.piper_list_id += 1
        self._emit_piper_list(self.piper_list_id)

    def refresh_piper_voices(self) -> None:
        if self._is_shutdown():
            return
        self.piper_list_id += 1
        self._emit_piper_list(self.piper_list_id)

    def speak_text(self, text: str) -> None:
        if self._is_shutdown():
            return
        clean = (text or "").strip() or self._get_last_dst().strip()
        if not clean:
            self._toast(tr("Nothing to speak yet", "AppController"))
            return
        cfg = self._get_cfg()
        options = {
            "engine": str(getattr(cfg, "tts_engine", "auto") or "auto"),
            "voice": str(getattr(cfg, "tts_voice", "") or ""),
            "rate": int(getattr(cfg, "tts_rate", 175) or 175),
            "duck": bool(getattr(cfg, "tts_duck_audio", False)),
            "duck_volume": int(getattr(cfg, "tts_duck_volume", 30) or 30),
        }
        self.speak_req_id += 1
        self.speaking = True
        self.error = ""
        self._tts_changed()
        self._emit_speak(self.speak_req_id, clean, options)

    def speak_current(self, speak=None) -> None:
        target = self.target()
        last_src = self._get_last_src()
        last_dst = self._get_last_dst()
        text = last_src if target == "source" else last_dst
        (speak or self.speak_text)(text or last_dst or last_src)

    def stop_speaking(self) -> None:
        if not self._is_shutdown():
            self.speak_req_id += 1
            if self.speaking:
                self.speaking = False
                self._tts_changed()
        try:
            self._emit_stop()
        except Exception:
            pass
        try:
            from .speak import stop
            stop()
        except Exception as exc:
            if not self._is_shutdown():
                self.error = tr(
                    'Could not stop speech: {arg0}', 'AppController').format(
                        arg0=(exc))
                self._tts_changed()
                self._toast(self.error)

    def auto_speak(self, src: str, dst: str, speak=None) -> None:
        try:
            if not bool(getattr(
                    self._get_cfg(), "tts_auto_read", False)):
                return
            target = self.target()
            text = src if target == "source" else dst
            if text:
                (speak or self.speak_text)(text)
        except Exception as exc:
            message = tr(
                'Auto-read failed: {arg0}', 'AppController').format(
                    arg0=(str(exc).strip() or type(exc).__name__))
            self.error = message
            self._tts_changed()
            self._toast(message)

    # -- Piper commands --------------------------------------------------
    def download_piper_voice(self, voice_id: str, source: str = "") -> bool:
        if self._is_shutdown():
            return False
        from . import voices as voices_mod
        raw = str(voice_id or "").strip()
        src = str(source or "").strip()
        if "://" in raw and not src:
            src = raw
            try:
                raw = voices_mod.voice_id_from_url(raw)
            except Exception as exc:
                message = str(exc) or tr(
                    "Invalid Piper voice URL", "AppController")
                self.piper_error = message
                self._piper_changed()
                self._toast(message)
                return False
        try:
            vid = voices_mod.normalize_piper_voice_id(raw)
        except Exception as exc:
            message = str(exc) or tr(
                "Invalid Piper voice id", "AppController")
            self.piper_error = message
            self._piper_changed()
            self._toast(message)
            return False
        if self.piper_busy:
            self._toast(tr(
                "Another Piper voice operation is already running",
                "AppController"))
            return False
        self.piper_download_id += 1
        self.piper_busy = True
        self.piper_operation = "download"
        self.piper_progress = 0.0
        self.piper_stage = tr("Queued", "AppController")
        self.piper_error = ""
        self._piper_changed()
        self._emit_piper_download(self.piper_download_id, vid, src)
        return True

    def import_piper_voice(self, path: str, voice_id: str = "") -> bool:
        if self._is_shutdown():
            return False
        raw_path = str(path or "").strip()
        if not raw_path:
            message = tr(
                "Choose a Piper .onnx model file to import", "AppController")
            self.piper_error = message
            self._piper_changed()
            self._toast(message)
            return False
        if self.piper_busy:
            self._toast(tr(
                "Another Piper voice operation is already running",
                "AppController"))
            return False
        self.piper_import_id += 1
        self.piper_busy = True
        self.piper_operation = "import"
        self.piper_progress = 0.0
        self.piper_stage = tr("Queued", "AppController")
        self.piper_error = ""
        self._piper_changed()
        self._emit_piper_import(
            self.piper_import_id, raw_path, str(voice_id or "").strip())
        return True

    def remove_piper_voice(self, voice_id: str) -> bool:
        if self._is_shutdown():
            return False
        raw = str(voice_id or "").strip()
        if not raw:
            message = tr("Piper voice id is required", "AppController")
            self.piper_error = message
            self._piper_changed()
            self._toast(message)
            return False
        if self.piper_busy:
            self._toast(tr(
                "Another Piper voice operation is already running",
                "AppController"))
            return False
        self.piper_remove_id += 1
        self.piper_busy = True
        self.piper_operation = "remove"
        self.piper_progress = 0.0
        self.piper_stage = tr("Queued", "AppController")
        self.piper_error = ""
        self._piper_changed()
        self._emit_piper_remove(self.piper_remove_id, raw)
        return True

    def cancel_piper_operation(self) -> None:
        if self._is_shutdown() or not self.piper_busy:
            return
        self.piper_stage = tr("Cancelling…", "AppController")
        self._piper_changed()
        self._emit_piper_cancel()

    # -- worker result handlers -----------------------------------------
    def on_tts_voices(self, request_id: int, snapshot) -> None:
        if self._is_shutdown() or request_id != self.voices_req_id:
            return
        if isinstance(snapshot, dict):
            raw_voices = snapshot.get("voices")
            if isinstance(raw_voices, list):
                cleaned: list[dict] = []
                for entry in raw_voices:
                    if isinstance(entry, dict):
                        cleaned.append(dict(entry))
                    elif entry is not None:
                        text = str(entry)
                        cleaned.append({
                            "id": text, "name": text, "engine": "",
                            "language": "", "path": "", "metadata": {},
                        })
                self.voices = cleaned
            engines = snapshot.get("engines")
            if isinstance(engines, list):
                self.engines = [str(e) for e in engines]
            available = snapshot.get("available_engines")
            if isinstance(available, list):
                self.available_engines = [str(e) for e in available]
            optional = snapshot.get("optional")
            if isinstance(optional, dict):
                self.optional = dict(optional)
            error = str(snapshot.get("error") or "")
            if error:
                self.error = error
        elif isinstance(snapshot, list):
            self.voices = [
                dict(v) if isinstance(v, dict) else {
                    "id": str(v), "name": str(v), "engine": "",
                    "language": "", "path": "", "metadata": {},
                } for v in snapshot
            ]
        self._refresh_report()
        self._tts_changed()

    def on_tts_speak_ready(self, request_id: int, ok: bool,
                           engine: str, error: str) -> None:
        if self._is_shutdown() or request_id != self.speak_req_id:
            return
        self.speaking = False
        self.error = "" if ok else str(
            error or tr("Speech failed", "AppController"))
        self._tts_changed()
        if not ok:
            self._toast(tr('Speech failed: {arg0}', 'AppController').format(
                arg0=(self.error)))

    def apply_piper_snapshot(self, snapshot) -> None:
        if not isinstance(snapshot, dict) or snapshot.get("busy"):
            return
        if "available" in snapshot:
            self.piper_available = bool(snapshot.get("available"))
        if isinstance(snapshot.get("voices"), list):
            self.piper_voices = [
                dict(v) if isinstance(v, dict) else v
                for v in snapshot.get("voices") or []
            ]
        elif isinstance(snapshot.get("installed_voices"), list):
            self.piper_voices = [
                dict(v) if isinstance(v, dict) else v
                for v in snapshot.get("installed_voices") or []
            ]
        if snapshot.get("managed_dir"):
            self.piper_managed_dir = str(snapshot.get("managed_dir"))
        if snapshot.get("cache_dir"):
            self.piper_cache_dir = str(snapshot.get("cache_dir"))
        if snapshot.get("base_url"):
            self.piper_base_url = str(snapshot.get("base_url"))
        status = str(snapshot.get("status") or "")
        if status:
            self.piper_status = status
        error = str(snapshot.get("error") or "")
        if error:
            self.piper_error = error
        elif not self.piper_busy and status != "missing":
            self.piper_error = ""

    def on_piper_list(self, request_id: int, snapshot,
                      apply_snapshot=None) -> None:
        if self._is_shutdown() or request_id != self.piper_list_id:
            return
        if isinstance(snapshot, dict) and snapshot.get("busy"):
            self.piper_error = str(
                snapshot.get("error")
                or tr("Another Piper voice operation is already running",
                      "AppController"))
        else:
            (apply_snapshot or self.apply_piper_snapshot)(snapshot)
        self._refresh_report()
        self._piper_changed()

    def on_piper_progress(self, request_id: int, fraction: float,
                          message: str) -> None:
        if self._is_shutdown() or not self.piper_busy:
            return
        expected = (
            self.piper_download_id if self.piper_operation == "download"
            else self.piper_import_id if self.piper_operation == "import"
            else self.piper_remove_id if self.piper_operation == "remove"
            else -1
        )
        if request_id != expected:
            return
        try:
            self.piper_progress = max(0.0, min(1.0, float(fraction)))
        except (TypeError, ValueError):
            pass
        self.piper_stage = str(message or "")
        self._schedule_piper_changed()

    def finish_piper_operation(self, request_id: int, expected_id: int,
                               kind: str, ok: bool, message: str,
                               snapshot) -> None:
        if self._is_shutdown() or request_id != expected_id:
            return
        self._cancel_piper_changed()
        self.piper_busy = False
        self.piper_operation = ""
        self.piper_stage = str(message or "")
        if ok:
            self.piper_progress = 1.0
        self.apply_piper_snapshot(snapshot)
        if ok:
            if not isinstance(snapshot, dict) or not snapshot.get("error"):
                self.piper_error = ""
        else:
            self.piper_error = str(
                message or tr("Piper voice operation failed", "AppController"))
        if ok and isinstance(snapshot, dict) and isinstance(
                snapshot.get("voices"), list):
            piper_entries = [
                dict(v) for v in snapshot.get("voices") if isinstance(v, dict)]
            other = [
                v for v in self.voices
                if not (isinstance(v, dict) and v.get("engine") == "piper")
            ]
            self.voices = other + piper_entries
        self._refresh_report()
        self._piper_changed()
        if ok:
            self._tts_changed()
        fallbacks = {
            "download": (tr("Piper voice download failed", "AppController"),
                         tr("Piper voice downloaded", "AppController")),
            "import": (tr("Piper voice import failed", "AppController"),
                       tr("Piper voice imported", "AppController")),
            "remove": (tr("Piper voice remove failed", "AppController"),
                       tr("Piper voice removed", "AppController")),
        }
        fail_msg, ok_msg = fallbacks.get(
            kind, (tr("Piper operation failed", "AppController"),
                   tr("Done", "AppController")))
        self._toast(str(message or (ok_msg if ok else fail_msg)))

    def on_piper_download_ready(self, request_id: int, ok: bool,
                                message: str, snapshot) -> None:
        self.finish_piper_operation(
            request_id, self.piper_download_id, "download",
            ok, message, snapshot)

    def on_piper_import_ready(self, request_id: int, ok: bool,
                              message: str, snapshot) -> None:
        self.finish_piper_operation(
            request_id, self.piper_import_id, "import",
            ok, message, snapshot)

    def on_piper_remove_ready(self, request_id: int, ok: bool,
                              message: str, snapshot) -> None:
        self.finish_piper_operation(
            request_id, self.piper_remove_id, "remove",
            ok, message, snapshot)

    # -- resets ----------------------------------------------------------
    def reset_for_shutdown(self) -> None:
        self.speak_req_id += 1
        self.voices_req_id += 1
        self.piper_list_id += 1
        self.piper_download_id += 1
        self.piper_import_id += 1
        self.piper_remove_id += 1
        self.speaking = False
        self.piper_busy = False
        self.piper_operation = ""

    def stop_local_playback(self) -> None:
        try:
            from .speak import stop
            stop()
        except Exception:
            pass
