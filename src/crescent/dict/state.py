"""Qt-free dictionary UI state machine for the app controller."""
from __future__ import annotations

from ..i18n import tr


def probe_dict_capabilities(dict_service, inputs: dict) -> dict:
    """Build the dictionary portion of a capability probe result.

    Kept separate from the controller so the diagnostic/fallback contract is
    testable without Qt and matches the worker probe exactly.
    """
    data: dict = {}
    try:
        if dict_service is None:
            raise RuntimeError("dict probe unavailable")
        path = str((inputs or {}).get("dict_jmdict_path") or "") or None
        snap = dict_service.diagnostics(jmdict_path=path)
        if isinstance(snap, dict):
            data["dict_status"] = snap
            data["dict_caps"] = list(
                dict_service.capabilities_from_status(snap))
    except Exception as exc:
        status = {
            "source": (inputs or {}).get("dict_source") or "auto",
            "jmdict": {"available": False, "entries": None, "error": str(exc)},
            "yomitan": {"count": 0, "dictionaries": []},
            "tokenizer": {"available": False, "error": str(exc), "hint": ""},
        }
        data["dict_status"] = status
        try:
            data["dict_caps"] = list(
                dict_service.capabilities_from_status(status)
                if dict_service is not None else [])
        except Exception:
            data["dict_caps"] = []
    return data


class DictionaryState:
    """Owns dictionary lookup/download/import/status state and transitions.

    The UI controller injects plain callables for configuration, capabilities,
    worker signals, and notifications so this module stays independent of Qt.
    """

    def __init__(
        self,
        *,
        get_cfg,
        get_settings,
        is_shutdown,
        get_last_src,
        emit_lookup,
        emit_status,
        emit_download,
        emit_import,
        emit_remove,
        state_changed,
        toast,
        configure_worker,
        refresh_capabilities,
        get_capabilities,
        set_capabilities,
        refresh_report,
    ) -> None:
        self._get_cfg = get_cfg
        self._get_settings = get_settings
        self._is_shutdown = is_shutdown
        self._get_last_src = get_last_src
        self._emit_lookup = emit_lookup
        self._emit_status = emit_status
        self._emit_download = emit_download
        self._emit_import = emit_import
        self._emit_remove = emit_remove
        self._state_changed = state_changed
        self._toast = toast
        self._configure_worker = configure_worker
        self._refresh_capabilities = refresh_capabilities
        self._get_capabilities = get_capabilities
        self._set_capabilities = set_capabilities
        self._refresh_report = refresh_report

        self.results: list[dict] = []
        self.query = ""
        self.req_id = 0
        self.status: dict = {}
        self.busy = False
        self.operation = ""
        self.error = ""
        self.status_id = 0
        self.download_id = 0
        self.import_id = 0
        self.remove_id = 0
        self.lookup_busy = False
        self.lookup_error = ""
        self.panel_visible = False

    # -- derived state ---------------------------------------------------
    def source(self) -> str:
        try:
            from . import service as dict_service
            return dict_service.normalize_source(
                getattr(self._get_cfg(), "dict_source", "auto"))
        except Exception:
            return "auto"

    def source_choices(self) -> list[str]:
        return ["auto", "offline", "jmdict", "yomitan", "jisho"]

    def status_copy(self) -> dict:
        return dict(self.status or {})

    def jmdict_available(self) -> bool:
        return bool((self.status.get("jmdict") or {}).get("available"))

    def jmdict_detail(self) -> str:
        jm = self.status.get("jmdict") or {}
        if not jm.get("available"):
            return str(jm.get("error") or tr("Not downloaded", "AppController"))
        entries = jm.get("entries")
        source = jm.get("source", "jmdict")
        if entries is None:
            return tr(
                "Downloaded · {source}", "AppController").format(source=source)
        return tr("{entries} entries · {source}", "AppController").format(
            entries=entries, source=source)

    def offline_available(self) -> bool:
        jm = bool((self.status.get("jmdict") or {}).get("available"))
        ym = int((self.status.get("yomitan") or {}).get("count") or 0)
        return jm or ym > 0

    def yomitan_dictionaries(self) -> list[dict]:
        try:
            return list((self.status.get("yomitan") or {}).get(
                "dictionaries") or [])
        except Exception:
            return []

    def tokenizer_available(self) -> bool:
        return bool((self.status.get("tokenizer") or {}).get("available"))

    def tokenizer_enabled(self) -> bool:
        return bool(getattr(self._get_cfg(), "dict_tokenizer", True))

    def report_line(self) -> str:
        dict_snap = self.status or {}
        jm = dict_snap.get("jmdict") or {}
        ym = dict_snap.get("yomitan") or {}
        tk = dict_snap.get("tokenizer") or {}
        jm_state = ("ready" if jm.get("available") else "not installed")
        if jm.get("entries") is not None:
            jm_state += f" ({jm.get('entries')} entries)"
        return (
            f"Dictionary: source={self.source()}, JMdict={jm_state}, "
            f"Yomitan={int(ym.get('count') or 0)}, "
            f"tokenizer={'ready' if tk.get('available') else 'unavailable'}")

    # -- status / capabilities ------------------------------------------
    def refresh_status_sync(self) -> None:
        try:
            from . import service as dict_service
            cfg = self._get_cfg()
            path = str(getattr(cfg, "dict_jmdict_path", "") or "") or None
            snap = dict_service.diagnostics(jmdict_path=path)
            if isinstance(snap, dict):
                self.status = snap
        except Exception as exc:
            self.status = {
                "source": self.source(),
                "jmdict": {"available": False, "entries": None,
                           "error": str(exc)},
                "yomitan": {"count": 0, "dictionaries": []},
                "tokenizer": {"available": False, "error": str(exc),
                              "hint": ""},
            }

    def capability_entries(self) -> list[dict]:
        try:
            from . import service as dict_service
            return list(dict_service.capabilities_from_status(
                self.status or {}))
        except Exception:
            return []

    def cached_capability_entries(self, source: str) -> list[dict]:
        try:
            from . import service as dict_service
            return list(dict_service.capabilities_from_status({
                "source": source,
                "jmdict": {"available": False, "entries": None},
                "yomitan": {"count": 0, "dictionaries": []},
                "tokenizer": {"available": False, "hint": ""},
            }))
        except Exception:
            return []

    def capability_inputs(self) -> dict:
        cfg = self._get_cfg()
        return {
            "dict_jmdict_path": str(
                getattr(cfg, "dict_jmdict_path", "") or ""),
            "dict_source": str(
                getattr(cfg, "dict_source", "auto") or "auto"),
            "dict_status": dict(self.status or {}),
            "dict_caps": (
                self.capability_entries() if self.status else []),
        }

    def replace_capabilities(self) -> None:
        entries = self.capability_entries()
        names = {str(entry.get("name")) for entry in entries
                 if isinstance(entry, dict)}
        caps = [cap for cap in self._get_capabilities()
                if not (isinstance(cap, dict)
                        and str(cap.get("name")) in names)]
        caps.extend(entries)
        self._set_capabilities(caps)

    def apply_status(self, status) -> None:
        if isinstance(status, dict) and status:
            self.status = dict(status)
        else:
            self.refresh_status_sync()
        self.replace_capabilities()
        try:
            self._refresh_report()
        except Exception:
            pass

    def apply_capability_status(self, data: dict) -> None:
        if isinstance(data.get("dict_status"), dict) and data["dict_status"]:
            self.status = dict(data["dict_status"])

    # -- panel / config --------------------------------------------------
    def clear_results(self) -> None:
        if (self.results or self.query
                or self.lookup_busy or self.lookup_error):
            self.req_id += 1
            self.results = []
            self.query = ""
            self.lookup_busy = False
            self.lookup_error = ""
            self._state_changed()

    def set_source(self, source: str) -> None:
        try:
            from . import service as dict_service
            value = dict_service.normalize_source(source)
        except Exception:
            value = str(source or "auto").strip().lower() or "auto"
        settings = self._get_settings()
        try:
            settings.setValue("dict_source", value)
        except Exception:
            pass
        cfg = self._get_cfg()
        cfg.dict_source = value
        try:
            cfg.save()
        except Exception:
            pass
        try:
            settings.refresh()
        except Exception:
            pass
        self._configure_worker()
        self._refresh_capabilities()
        self._state_changed()

    def set_tokenizer_enabled(self, enabled: bool) -> None:
        if self._is_shutdown():
            return
        value = bool(enabled)
        settings = self._get_settings()
        try:
            settings.setValue("dict_tokenizer", value)
        except Exception:
            pass
        cfg = self._get_cfg()
        cfg.dict_tokenizer = value
        try:
            cfg.save()
        except Exception:
            pass
        try:
            settings.refresh()
        except Exception:
            pass
        self._configure_worker()
        self._refresh_capabilities()
        self._state_changed()

    def open_panel(self) -> None:
        if self._is_shutdown() or self.panel_visible:
            return
        self.panel_visible = True
        self._state_changed()

    def close_panel(self) -> None:
        if self._is_shutdown() or not self.panel_visible:
            return
        self.panel_visible = False
        self._state_changed()

    def toggle_panel(self) -> None:
        if self.panel_visible:
            self.close_panel()
        else:
            self.open_panel()

    def refresh_status(self) -> None:
        if self._is_shutdown():
            return
        self.status_id += 1
        self._emit_status(self.status_id)

    def clear_error(self) -> None:
        if self.error or self.lookup_error:
            self.error = ""
            self.lookup_error = ""
            self._state_changed()

    # -- worker result handlers -----------------------------------------
    def on_status(self, req_id: int, status, err: str) -> None:
        if self._is_shutdown() or req_id != self.status_id:
            return
        if err:
            self.error = str(err)
        else:
            self.error = ""
            self.apply_status(status)
        self._state_changed()

    def start_download(self, force: bool) -> None:
        if self._is_shutdown():
            return
        if self.busy:
            self._toast(tr(
                "A dictionary operation is already running", "AppController"))
            return
        self.download_id += 1
        self.busy = True
        self.operation = "update" if force else "download"
        self.error = ""
        self._emit_download(self.download_id, bool(force))
        self._state_changed()

    def download_jmdict(self) -> None:
        self.start_download(False)

    def update_jmdict(self) -> None:
        self.start_download(True)

    def refresh_jmdict(self) -> None:
        self.start_download(True)

    def import_yomitan(self, path: str) -> None:
        if self._is_shutdown():
            return
        clean = str(path or "").strip()
        if not clean:
            self._toast(tr("No Yomitan ZIP selected", "AppController"))
            return
        if self.busy:
            self._toast(tr(
                "A dictionary operation is already running", "AppController"))
            return
        self.import_id += 1
        self.busy = True
        self.operation = "import"
        self.error = ""
        self._emit_import(self.import_id, clean)
        self._state_changed()

    def remove_yomitan(self, identifier: str) -> None:
        if self._is_shutdown():
            return
        clean = str(identifier or "").strip()
        if not clean:
            self._toast(tr("No dictionary selected", "AppController"))
            return
        if self.busy:
            self._toast(tr(
                "A dictionary operation is already running", "AppController"))
            return
        self.remove_id += 1
        self.busy = True
        self.operation = "remove"
        self.error = ""
        self._emit_remove(self.remove_id, clean)
        self._state_changed()

    def finish_operation(self, req_id: int, expected_id: int,
                         ok: bool, message: str, status) -> None:
        if self._is_shutdown() or req_id != expected_id:
            return
        self.busy = False
        self.operation = ""
        self.error = "" if ok else str(
            message or tr("Dictionary operation failed", "AppController"))
        self.apply_status(status)
        self._toast(str(
            message or (
                tr("Dictionary ready", "AppController") if ok
                else tr("Dictionary operation failed", "AppController"))))
        self._state_changed()

    def on_download_ready(self, req_id: int, ok: bool,
                          message: str, status) -> None:
        self.finish_operation(
            req_id, self.download_id, ok, message, status)

    def on_import_ready(self, req_id: int, ok: bool,
                        message: str, status) -> None:
        self.finish_operation(req_id, self.import_id, ok, message, status)

    def on_remove_ready(self, req_id: int, ok: bool,
                        message: str, status) -> None:
        self.finish_operation(req_id, self.remove_id, ok, message, status)

    def lookup(self, word: str) -> None:
        if self._is_shutdown():
            return
        last_src = str(self._get_last_src() or "")
        w = (word or "").strip() or (
            last_src.strip().split(" ")[0] if last_src else "")
        if not w:
            self._toast(tr("Nothing to look up", "AppController"))
            return
        if self.lookup_busy and w == self.query:
            self._toast(tr(
                "Dictionary lookup already in progress", "AppController"))
            return
        self.query = w
        self.lookup_busy = True
        self.lookup_error = ""
        self.panel_visible = True
        self.req_id += 1
        self._emit_lookup(self.req_id, w)
        self._state_changed()

    def on_result(self, req_id: int, word: str, rows, err: str) -> None:
        if self._is_shutdown() or req_id != self.req_id:
            return
        self.lookup_busy = False
        if err:
            self.results = []
            message = tr(
                "Dictionary failed: {arg0}", "AppController").format(
                    arg0=(err))
            self.lookup_error = message
            self._toast(message)
        else:
            self.results = list(rows or [])
            if not self.results:
                message = tr(
                    "No dictionary entry for '{arg0}'",
                    "AppController").format(arg0=(word[:20]))
                self.lookup_error = message
                self._toast(message)
            else:
                self.lookup_error = ""
        self._state_changed()

    # -- resets ----------------------------------------------------------
    def reset_for_shutdown(self) -> None:
        self.status_id += 1
        self.download_id += 1
        self.import_id += 1
        self.remove_id += 1
        self.req_id += 1
        self.busy = False
        self.operation = ""
        self.lookup_busy = False
        self.lookup_error = ""
        self.panel_visible = False

    def reset_on_pause_inactive(self) -> bool:
        """Invalidate in-flight lookups and clear busy/error if present.

        Emits nothing; returns whether lookup state changed so the controller
        can combine it with the Anki reset in one notification.
        """
        self.req_id += 1
        changed = False
        if self.lookup_busy or self.lookup_error:
            self.lookup_busy = False
            self.lookup_error = ""
            changed = True
        return changed

    def reset_on_pause_active(self) -> None:
        self.req_id += 1
        self.lookup_busy = False
        self.lookup_error = ""

    def reset_live_display(self) -> None:
        self.results = []
        self.query = ""
        self.lookup_busy = False
        self.lookup_error = ""
