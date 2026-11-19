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
