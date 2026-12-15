from crescent.history import History


def test_history_add_dedupe():
    h = History(limit=3)
    assert h.add("a", "b", "google") is not None
    assert h.add("a", "b", "google") is None  # consecutive dupe
    h.add("c", "d", "deepl")
    h.add("e", "f", "x")
    h.add("g", "h", "y")
    assert len(h.entries) == 3
    assert h.last().src == "g"


def test_history_empty_ignored():
    h = History()
    assert h.add("", "", "google") is None
    assert h.last() is None


def test_history_save_load(tmp_path, monkeypatch):
    import crescent.config as C
    import crescent.history as H
    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(H, "config_dir", lambda: tmp_path)
    h = History()
    h.add("src1", "dst1", "p1", "rapid")
    h.save()
    h2 = History()
    h2.load()
    assert len(h2.entries) == 1
    assert h2.entries[0].dst == "dst1"


def test_history_update_set_override_and_edited_persistence(tmp_path, monkeypatch):
    import crescent.config as C
    import crescent.history as H
    from crescent.textio.transmem import TranslationMemory

    monkeypatch.setattr(C, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(H, "config_dir", lambda: tmp_path)
    h = History(limit=5)
    entry = h.add("こんにちは", "Hello", "google", "rapid",
                  src_lang="Japanese", dst_lang="English")
    assert entry is not None
    tm = TranslationMemory(str(tmp_path / "tm.json"))
    updated = h.set_override(0, "Hi!", tm)
    assert updated is entry
    assert entry.dst == "Hi!"
    assert entry.provider == "memory"
    assert entry.edited is True
    assert tm.lookup("Japanese", "English", "こんにちは") == "Hi!"
    h.save()
    h2 = History(limit=5)
    h2.load()
    assert h2.entries[0].edited is True
    assert h2.entries[0].provider == "memory"
    assert h2.entries[0].src_lang == "Japanese"
    assert h2.entries[0].dst_lang == "English"


def test_history_model_exposes_edited_and_source_row(qapp):
    from crescent.history import History
    from crescent.ui.models import HistoryFilterModel, HistoryModel

    h = History(limit=10)
    h.add("one", "uno", "google")
    h.add("two", "dos", "deepl")
    model = HistoryModel(h)
    assert model.updateEntry(1, "TWO!", provider="memory", edited=True)
    idx = model.index(1, 0)
    assert model.data(idx, HistoryModel.EditedRole) is True
    filt = HistoryFilterModel()
    filt.setSourceModel(model)
    filt.setNewestFirst(True)
    row = filt.entryAt(0)
    assert row["src"] == "two"
    assert row["edited"] is True
    assert row["sourceRow"] == 1
    assert row["src_lang"] == "" and row["dst_lang"] == ""


def test_controller_inline_override_updates_live_history_tm_and_overlay(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import crescent.pipeline as pipeline_mod
    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))
    from crescent.history import History
    from crescent.textio.transmem import TranslationMemory
    from crescent.ui.controller import AppController

    class FakeOverlay:
        def __init__(self):
            self.shown = []
            self.calls = []

        def __getattr__(self, name):
            if name.startswith("set_"):
                return lambda *args: self.calls.append((name, args))
            raise AttributeError(name)

        def show_text(self, *args):
            self.shown.append(args)

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    overlay = FakeOverlay()
    ctrl.overlay = overlay
    try:
        ctrl.cfg.src_lang = "Japanese"
        ctrl.cfg.dst_lang = "English"
        ctrl.cfg.auto_detect_lang = False
        ctrl.cfg.clipboard_auto_output = "off"
        assert ctrl.history_model.add(
            "こんにちは", "Hello", "google", "rapid",
            src_lang="Japanese", dst_lang="English")
        ctrl._last_src = "こんにちは"
        ctrl._last_dst = "Hello"
        ctrl._last_provider = "google"
        ctrl._last_src_lang = "Japanese"

        # Inline history edit stores a TM override and marks the row edited.
        assert ctrl.editHistoryTranslation(0, "Hi!")
        entry = ctrl.history_model.entryAt(0)
        assert entry.dst == "Hi!"
        assert entry.provider == "memory"
        assert entry.edited is True
        assert ctrl.translationMemoryStats["entries"] == 1
        assert ctrl.translation_memory.lookup(
            "Japanese", "English", "こんにちは") == "Hi!"
        assert ctrl.lastDst == "Hi!" and ctrl.lastProvider == "memory"
        assert overlay.shown[-1] == ("こんにちは", "Hi!", "memory")
        assert ctrl.translationOverrideError == ""

        # Live inline edit updates history rows, live display, quick result and
        # TM; only the edited row changes.
        assert ctrl.history_model.add("別の", "Other", "google")
        assert ctrl.history_model.add("こんにちは", "Again", "google")
        ctrl._last_src = "こんにちは"
        ctrl._last_dst = "Again"
        ctrl._last_provider = "google"
        ctrl._quick_src = "こんにちは"
        ctrl._quick_dst = "Again"
        ctrl._quick_provider = "google"
        ctrl._quick_message = ""
        assert ctrl.editLastTranslation("Greetings")
        assert ctrl.lastDst == "Greetings"
        assert ctrl.lastProvider == "memory"
        assert ctrl._quick_dst == "Greetings"
        assert ctrl._quick_provider == "memory"
        assert ctrl.translation_memory.lookup(
            "Japanese", "English", "こんにちは") == "Greetings"
        for row in range(ctrl.history_model.rowCount()):
            e = ctrl.history_model.entryAt(row)
            if e.src == "こんにちは":
                assert e.dst == "Greetings"
                assert e.edited is True
                assert e.provider == "memory"
        assert ctrl.history_model.entryAt(1).src == "別の"
        assert ctrl.history_model.entryAt(1).edited is False
        assert overlay.shown[-1] == ("こんにちは", "Greetings", "memory")
        assert "memory" in ctrl.lastProvider

        # History file persistence includes the edited marker and languages.
        ctrl.history.save()
        reloaded = History()
        reloaded.load()
        matching = [e for e in reloaded.entries if e.src == "こんにちは"]
        assert matching and all(e.edited for e in matching)
        assert all(e.provider == "memory" for e in matching)
        assert TranslationMemory().lookup(
            "Japanese", "English", "こんにちは") == "Greetings"

        # Empty and stale edits are rejected with a visible error.
        assert not ctrl.editHistoryTranslation(0, "   ")
        assert ctrl.translationOverrideError == "Translation cannot be empty"
        assert not ctrl.editHistoryTranslation(99, "x")
        assert ctrl.translationOverrideError
        assert not ctrl.editLastTranslation("  ")
        assert ctrl.translationOverrideError
        ctrl.clearTranslationOverrideError()
        assert ctrl.translationOverrideError == ""
        assert ctrl.translation_memory.lookup(
            "Japanese", "English", "こんにちは") == "Greetings"
    finally:
        ctrl.shutdown()
        qapp.processEvents()
