"""Standalone tests for the Qt-free dictionary UI state module."""
from __future__ import annotations

from crescent.dict.state import DictionaryState, probe_dict_capabilities


class FakeConfig:
    def __init__(self):
        self.dict_source = "auto"
        self.dict_jmdict_path = ""
        self.dict_tokenizer = True
        self.save_count = 0

    def save(self):
        self.save_count += 1


class FakeSettings:
    def __init__(self):
        self.values = {}
        self.refresh_count = 0

    def setValue(self, key, value):
        self.values[key] = value

    def refresh(self):
        self.refresh_count += 1


class Harness:
    def __init__(self):
        self.cfg = FakeConfig()
        self.settings = FakeSettings()
        self.shutdown = False
        self.last_src = ""
        self.events = []
        self.toasts = []
        self.caps = [
            {"name": "Other", "ok": True, "detail": "x"},
            {"name": "JMdict offline", "ok": False, "detail": "old"},
        ]
        self.configure_count = 0
        self.refresh_caps_count = 0
        self.report_count = 0
        self.state = DictionaryState(
            get_cfg=lambda: self.cfg,
            get_settings=lambda: self.settings,
            is_shutdown=lambda: self.shutdown,
            get_last_src=lambda: self.last_src,
            emit_lookup=lambda req_id, word: self.events.append(
                ("lookup", req_id, word)),
            emit_status=lambda req_id: self.events.append(("status", req_id)),
            emit_download=lambda req_id, force: self.events.append(
                ("download", req_id, force)),
            emit_import=lambda req_id, path: self.events.append(
                ("import", req_id, path)),
            emit_remove=lambda req_id, ident: self.events.append(
                ("remove", req_id, ident)),
            state_changed=lambda: self.events.append(("state",)),
            toast=self.toasts.append,
            configure_worker=self._configure,
            refresh_capabilities=self._refresh_caps,
            get_capabilities=lambda: self.caps,
            set_capabilities=self._set_caps,
            refresh_report=self._refresh_report,
        )

    def _configure(self):
        self.configure_count += 1
        self.events.append(("configure",))

    def _refresh_caps(self):
        self.refresh_caps_count += 1
        self.events.append(("refresh_caps",))

    def _set_caps(self, caps):
        self.caps = caps

    def _refresh_report(self):
        self.report_count += 1
        self.events.append(("report",))


def test_lookup_transitions_guards_and_stale_results():
    h = Harness()
    s = h.state

    s.lookup("")
    assert h.toasts[-1] == "Nothing to look up"
    assert h.events == []

    h.last_src = "日本 です"
    s.lookup("")
    assert s.query == "日本"
    assert s.lookup_busy is True
    assert s.panel_visible is True
    assert s.req_id == 1
    assert ("lookup", 1, "日本") in h.events
    assert h.events[-1] == ("state",)

    h.events.clear()
    s.lookup("日本")
    assert h.toasts[-1] == "Dictionary lookup already in progress"
    assert not [e for e in h.events if e[0] == "lookup"]

    s.lookup("語")
    assert s.req_id == 2 and s.query == "語"
    s.on_result(1, "日本", [{"word": "stale"}], "")
    assert s.lookup_busy is True
    assert s.results == []

    rows = [{"word": "語", "meanings": ["word"]}]
    s.on_result(2, "語", rows, "")
    assert s.lookup_busy is False
    assert s.results == rows
    assert s.lookup_error == ""

    s.lookup("bad")
    bad_id = s.req_id
    s.on_result(bad_id, "bad", [], "network down")
    assert s.lookup_error == "Dictionary failed: network down"
    assert s.results == []
    assert h.toasts[-1] == "Dictionary failed: network down"

    s.clear_error()
    assert s.error == "" and s.lookup_error == ""

    s.lookup("missing")
    missing_id = s.req_id
    s.on_result(missing_id, "x" * 30, None, "")
    assert s.results == []
    assert s.lookup_error == "No dictionary entry for '" + "x" * 20 + "'"

    s.lookup("late")
    late_id = s.req_id
    s.clear_results()
    assert s.results == [] and s.query == ""
    assert s.lookup_busy is False
    assert s.req_id == late_id + 1
    s.on_result(late_id, "late", [{"word": "late"}], "")
    assert s.results == []

    # Shutdown drops late lookup results.
    s.lookup("again")
    again_id = s.req_id
    h.shutdown = True
    s.on_result(again_id, "again", rows, "")
    assert s.results == []


def test_source_tokenizer_panel_config_writes():
    h = Harness()
    s = h.state

    s.set_source("EDICT")
    assert s.source() == "jmdict"
    assert h.cfg.dict_source == "jmdict"
    assert h.settings.values["dict_source"] == "jmdict"
    assert h.cfg.save_count == 1
    assert h.settings.refresh_count == 1
    assert h.configure_count == 1
    assert h.refresh_caps_count == 1
    assert h.events[-3:] == [
        ("configure",), ("refresh_caps",), ("state",)]

    h.events.clear()
    s.set_tokenizer_enabled(False)
    assert s.tokenizer_enabled() is False
    assert h.cfg.dict_tokenizer is False
    assert h.settings.values["dict_tokenizer"] is False
    assert h.cfg.save_count == 2
    assert h.settings.refresh_count == 2
    assert h.configure_count == 2
    assert h.refresh_caps_count == 2
    assert h.events[-1] == ("state",)

    h.shutdown = True
    s.set_tokenizer_enabled(True)
    assert h.cfg.dict_tokenizer is False

    h.shutdown = False
    h.events.clear()
    s.open_panel()
    assert s.panel_visible is True
    assert h.events == [("state",)]
    s.open_panel()
    assert h.events == [("state",)]
    s.toggle_panel()
    assert s.panel_visible is False
    s.toggle_panel()
    assert s.panel_visible is True
    s.close_panel()
    assert s.panel_visible is False
    h.shutdown = True
    s.open_panel()
    assert s.panel_visible is False


def test_operations_status_capabilities_and_stale_guards(monkeypatch):
    from crescent.dict import service

    h = Harness()
    s = h.state

    s.start_download(False)
    assert s.download_id == 1 and s.busy is True
    assert s.operation == "download" and s.error == ""
    assert ("download", 1, False) in h.events
    assert h.events[-1] == ("state",)
    assert s.start_download(True) is None
    assert h.toasts[-1] == "A dictionary operation is already running"

    h.events.clear()
    s.on_download_ready(0, False, "stale", {})
    assert s.busy is True and s.error == "" and h.events == []

    status = {
        "source": "auto",
        "jmdict": {"available": True, "entries": 2, "source": "jmdict"},
        "yomitan": {"count": 1, "dictionaries": [
            {"id": "d1", "title": "Dict", "entries": 3}]},
        "tokenizer": {"available": False},
    }
    s.on_download_ready(1, True, "Offline dictionary ready", status)
    assert s.busy is False and s.operation == ""
    assert s.status["jmdict"]["entries"] == 2
    assert h.toasts[-1] == "Offline dictionary ready"
    assert h.report_count == 1
    assert h.events[-1] == ("state",)
    names = [c["name"] for c in h.caps]
    assert "Other" in names
    assert names.count("JMdict offline") == 1
    assert s.jmdict_available() is True
    assert s.jmdict_detail().startswith("2 entries")
    assert s.offline_available() is True
    assert s.yomitan_dictionaries()[0]["title"] == "Dict"
    assert s.tokenizer_available() is False
    assert "Dictionary: source=auto, JMdict=ready (2 entries)" in s.report_line()

    # Failed update falls back to synchronous diagnostics.
    monkeypatch.setattr(service, "diagnostics", lambda **kw: {
        "source": "auto",
        "jmdict": {"available": False, "entries": None, "error": "missing"},
        "yomitan": {"count": 0, "dictionaries": []},
        "tokenizer": {"available": False},
    })
    h.events.clear()
    s.update_jmdict()
    assert s.download_id == 2 and s.operation == "update"
    s.on_download_ready(2, False, "", {})
    assert s.busy is False and s.operation == ""
    assert s.error == "Dictionary operation failed"
    assert s.status["jmdict"]["error"] == "missing"
    assert s.jmdict_detail() == "missing"
    assert h.toasts[-1] == "Dictionary operation failed"

    # Import/remove.
    s.import_yomitan("  ")
    assert h.toasts[-1] == "No Yomitan ZIP selected"
    h.events.clear()
    s.import_yomitan(" /tmp/dict.zip ")
    assert s.import_id == 1 and s.busy and s.operation == "import"
    assert ("import", 1, "/tmp/dict.zip") in h.events
    s.on_import_ready(999, True, "stale", status)
    assert s.busy is True
    s.on_import_ready(1, True, "Imported", status)
    assert s.busy is False and s.status == status
    assert h.toasts[-1] == "Imported"

    s.remove_yomitan("")
    assert h.toasts[-1] == "No dictionary selected"
    h.events.clear()
    s.remove_yomitan(" d1 ")
    assert s.remove_id == 1 and s.operation == "remove"
    assert ("remove", 1, "d1") in h.events
    s.on_remove_ready(1, True, "", status)
    assert s.error == "" and h.toasts[-1] == "Dictionary ready"

    # Worker status refresh and stale/error handling.
    h.events.clear()
    s.refresh_status()
    assert s.status_id == 1
    assert ("status", 1) in h.events
    s.on_status(0, {"stale": True}, "")
    assert s.status == status
    s.on_status(1, {}, "probe failed")
    assert s.error == "probe failed"
    s.on_status(1, status | {"tokenizer": {"available": True}}, "")
    assert s.error == "" and s.tokenizer_available() is True

    # Capability inputs include status and entries; cached fallback works.
    inputs = s.capability_inputs()
    assert inputs["dict_source"] == "auto"
    assert inputs["dict_status"] == s.status
    assert any(c["name"] == "JMdict offline" for c in inputs["dict_caps"])
    assert s.cached_capability_entries("auto")
    assert s.capability_inputs()["dict_jmdict_path"] == ""


def test_pause_shutdown_and_live_display_resets():
    h = Harness()
    s = h.state

    s.lookup("日本")
    s.on_result(s.req_id, "日本", [{"word": "日本"}], "")
    s.lookup("late")
    old_req = s.req_id
    changed = s.reset_on_pause_inactive()
    assert changed is True
    assert s.req_id == old_req + 1
    assert s.lookup_busy is False and s.lookup_error == ""
    assert s.results == [{"word": "日本"}]
    assert s.query == "late"
    assert s.panel_visible is True
    assert s.reset_on_pause_inactive() is False
    assert s.req_id == old_req + 2

    s.lookup("again")
    old_req = s.req_id
    s.reset_on_pause_active()
    assert s.req_id == old_req + 1
    assert s.lookup_busy is False and s.lookup_error == ""

    s.reset_live_display()
    assert s.results == [] and s.query == ""
    assert s.lookup_busy is False and s.lookup_error == ""
    assert s.panel_visible is True

    s.status = {"source": "auto"}
    s.results = [{"word": "keep"}]
    s.query = "keep"
    s.panel_visible = True
    ids = (s.status_id, s.download_id, s.import_id, s.remove_id, s.req_id)
    h.shutdown = True
    s.reset_for_shutdown()
    assert (s.status_id, s.download_id, s.import_id,
            s.remove_id, s.req_id) == tuple(x + 1 for x in ids)
    assert s.busy is False and s.operation == ""
    assert s.lookup_busy is False and s.lookup_error == ""
    assert s.panel_visible is False
    assert s.status == {"source": "auto"}
    assert s.results == [{"word": "keep"}]

    h.events.clear()
    s.lookup("blocked")
    s.start_download(False)
    s.import_yomitan("/tmp/x.zip")
    s.remove_yomitan("id")
    s.refresh_status()
    assert h.events == []


def test_probe_dict_capabilities_contract():
    class FakeService:
        def __init__(self, snap=None, exc=None):
            self.snap = snap
            self.exc = exc

        def diagnostics(self, **kwargs):
            if self.exc is not None:
                raise self.exc
            return self.snap

        def capabilities_from_status(self, status):
            return [{"name": "Dict", "status": status.get("source")}]

    snap = {
        "source": "jisho",
        "jmdict": {"available": True, "entries": 2},
        "yomitan": {"count": 0, "dictionaries": []},
        "tokenizer": {"available": False},
    }
    out = probe_dict_capabilities(FakeService(snap), {
        "dict_jmdict_path": "/tmp/a.edict", "dict_source": "jisho"})
    assert out["dict_status"] == snap
    assert out["dict_caps"] == [{"name": "Dict", "status": "jisho"}]

    out = probe_dict_capabilities(None, {"dict_source": "jisho"})
    assert out["dict_status"]["source"] == "jisho"
    assert out["dict_status"]["jmdict"]["error"] == "dict probe unavailable"
    assert out["dict_caps"] == []

    out = probe_dict_capabilities(FakeService(exc=RuntimeError("boom")), {})
    assert out["dict_status"]["source"] == "auto"
    assert out["dict_status"]["jmdict"]["error"] == "boom"
    assert out["dict_caps"] == [{"name": "Dict", "status": "auto"}]

    # Non-dict diagnostics preserve the inputs without adding overrides.
    assert probe_dict_capabilities(FakeService(snap="bogus"), {}) == {}


def test_status_derived_fields():
    h = Harness()
    s = h.state
    assert s.jmdict_detail() == "Not downloaded"
    assert s.offline_available() is False
    s.status = {
        "jmdict": {"available": True, "entries": None, "source": "edict2"},
        "yomitan": {"count": 0, "dictionaries": []},
        "tokenizer": {"available": True},
    }
    assert s.jmdict_detail() == "Downloaded · edict2"
    assert s.offline_available() is True
    assert s.tokenizer_available() is True
    s.status = {"jmdict": {"available": False}, "yomitan": {"count": 2}}
    assert s.offline_available() is True
    assert s.status_copy() == s.status and s.status_copy() is not s.status
