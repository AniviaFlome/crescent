"""Qt models: history, filter, profiles, provider chain."""
import time

import pytest

from crescent.config import Profile, Region
from crescent.history import History, HistoryEntry
from crescent.ui.models import (
    HistoryFilterModel,
    HistoryModel,
    ProfileListModel,
    ProviderModel,
)


@pytest.fixture
def history_model(qapp):
    model = HistoryModel(History(limit=10))
    model.add("こんにちは", "Hello", "google", "rapid")
    model.add("さようなら", "Goodbye", "deepl", "manga")
    return model


def test_history_model_prunes_evicted_rows_and_proxy_mapping(qapp):
    model = HistoryModel(History(limit=2))
    filtered = HistoryFilterModel()
    filtered.setSourceModel(model)
    filtered.setProviderFilter("deepl")
    model.add("old", "OLD", "google")
    model.add("middle", "MIDDLE", "deepl")
    model.add("new", "NEW", "deepl")
    assert model.count == len(model.history.entries) == 2
    assert [model.entryAt(i).src for i in range(model.count)] == ["middle", "new"]
    assert filtered.rowCount() == 2
    assert filtered.entryAt(0)["src"] == "middle"
    assert filtered.entryAt(1)["src"] == "new"


def test_filtered_index_role_is_proxy_row(history_model):
    filtered = HistoryFilterModel()
    filtered.setSourceModel(history_model)
    filtered.setProviderFilter("deepl")
    index = filtered.index(0, 0)
    assert filtered.mapToSource(index).row() == 1
    assert filtered.data(index, HistoryModel.IndexRole) == 0
    assert filtered.entryAt(filtered.data(index, HistoryModel.IndexRole))["dst"] == "Goodbye"


def test_pruning_does_not_restore_cleared_session_view(qapp):
    model = HistoryModel(History(limit=2))
    model.add("hidden", "HIDDEN", "google")
    model.clearView()
    model.add("one", "ONE", "google")
    model.add("two", "TWO", "google")
    model.add("three", "THREE", "google")
    assert [model.entryAt(i).src for i in range(model.count)] == ["two", "three"]
    model.setLimit(1)
    assert model.count == 1
    assert model.entryAt(0).src == "three"


def test_explicit_empty_provider_chain_stays_empty(qapp):
    assert ProviderModel([]).names == []
    assert ProviderModel().names == ["google"]


def test_history_model_roles(history_model):
    assert history_model.rowCount() == 2
    assert history_model.count == 2
    index = history_model.index(0, 0)
    assert history_model.data(index, HistoryModel.SrcRole) == "こんにちは"
    assert history_model.data(index, HistoryModel.DstRole) == "Hello"
    assert history_model.data(index, HistoryModel.ProviderRole) == "google"
    assert history_model.data(index, HistoryModel.EngineRole) == "rapid"
    assert history_model.data(index, HistoryModel.IndexRole) == 0
    assert "こんにちは" in history_model.data(index)
    assert history_model.data(index, HistoryModel.EditedRole) is False
    assert set(history_model.roleNames().values()) == {
        b"src", b"dst", b"provider", b"engine", b"time", b"timestamp",
        b"index", b"latency", b"edited"}


def test_history_model_rejects_empty_and_duplicate_lines(history_model):
    assert history_model.add("", "x", "google") is False
    assert history_model.add("さようなら", "Goodbye again", "google") is False
    assert history_model.count == 2


def test_history_model_clear_and_reload(history_model):
    history_model.clear()
    assert history_model.count == 0
    history_model.history.entries.append(HistoryEntry("a", "b", "google"))
    history_model.reload()
    assert history_model.count == 1


def test_history_filter_search_and_provider(history_model):
    filter_model = HistoryFilterModel()
    filter_model.setSourceModel(history_model)
    assert filter_model.rowCount() == 2

    filter_model.setSearchText("goodbye")
    assert filter_model.rowCount() == 1
    assert filter_model.entryAt(0)["dst"] == "Goodbye"

    filter_model.setSearchText("")
    filter_model.setProviderFilter("google")
    assert filter_model.rowCount() == 1
    assert filter_model.entryAt(0)["src"] == "こんにちは"
    assert filter_model.entryAt(99) == {}


def test_history_filter_session_only(qapp):
    model = HistoryModel(History(limit=10))
    filter_model = HistoryFilterModel()
    filter_model.setSourceModel(model)

    model.history.entries.append(HistoryEntry("old", "line", "google", t=0.0))
    model.reload()
    model.add("new", "line", "google")
    assert filter_model.rowCount() == 2
    filter_model.setSessionOnly(True)
    assert filter_model.rowCount() == 1
    assert filter_model.entryAt(0)["src"] == "new"


def test_reset_session_hides_existing_rows_with_equal_timestamps(qapp, monkeypatch):
    import crescent.ui.models as models_module

    monkeypatch.setattr(models_module.time, "time", lambda: 1000.0)
    store = History(limit=10)
    store.entries = [HistoryEntry("before", "BEFORE", "google", t=1000.0)]
    model = HistoryModel(store)
    recent = HistoryFilterModel()
    recent.setSourceModel(model)
    recent.setSessionOnly(True)
    assert recent.count == 1
    notified = []
    recent.changed.connect(lambda: notified.append(recent.count))
    recent.resetSession()
    assert recent.count == 0
    assert notified[-1] == 0
    assert model.count == 1

    # A new entry in the very same clock tick must still be visible.
    store.entries.append(HistoryEntry("after", "AFTER", "google", t=1000.0))
    model.reload()
    assert recent.count == 1
    assert recent.entryAt(0)["src"] == "after"
    assert notified[-1] == 1
    assert model.count == 2
    recent.resetSession()
    assert recent.count == 0
    assert model.count == 2


def test_profile_list_model(qapp, tmp_path, monkeypatch):
    from crescent import config

    monkeypatch.setattr(config, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path / "profiles")

    profile = Profile(name="alpha", region=Region(10, 20, 640, 360),
                      src_lang="Japanese", dst_lang="English")
    profile.last_used = time.time()
    profile.save()

    model = ProfileListModel("alpha")
    assert model.names == ["alpha"]
    index = model.index(0, 0)
    assert model.data(index, ProfileListModel.NameRole) == "alpha"
    assert model.data(index, ProfileListModel.RegionRole) == "640×360"
    assert model.data(index, ProfileListModel.LangRole) == "Japanese → English"
    assert model.data(index, ProfileListModel.ActiveRole) is True
    assert model.data(index, ProfileListModel.ValidRole) is True
    assert model.profileAt(0).name == "alpha"
    assert model.profileAt(5) is None

    model.setActive("other")
    assert model.data(index, ProfileListModel.ActiveRole) is False


def test_provider_model_chain_editing(qapp):
    model = ProviderModel(["google", "deepl"])
    assert model.names == ["google", "deepl"]
    assert model.count == 2
    assert model.enabledNames == ["google", "deepl"]

    model.add("ollama:qwen")
    assert model.names[-1] == "ollama:qwen"
    index = model.index(2, 0)
    assert model.data(index, ProviderModel.KindRole) == "ollama"
    assert model.data(index, ProviderModel.DisplayRole) == "Ollama · qwen"

    model.add("google")  # duplicate ignored
    assert model.count == 3

    model.moveUp(2)
    assert model.names == ["google", "ollama:qwen", "deepl"]
    model.moveDown(0)
    assert model.names == ["ollama:qwen", "google", "deepl"]

    model.setEnabled(1, False)
    assert model.enabledNames == ["ollama:qwen", "deepl"]

    model.setStatus("deepl", "down", "missing key")
    assert model.data(model.index(2, 0), ProviderModel.StatusRole) == "down"
    assert model.data(model.index(2, 0), ProviderModel.DetailRole) == "missing key"

    model.removeAt(0)
    assert model.names == ["google", "deepl"]
    model.removeAt(99)  # out of range is a no-op
    assert model.count == 2


def test_provider_model_display_names(qapp):
    model = ProviderModel(["google", "deepl", "ollama", "ollama:qwen", "custom"])
    displays = [model.data(model.index(i, 0), ProviderModel.DisplayRole)
                for i in range(model.count)]
    assert displays == ["Google (free)", "DeepL", "Ollama",
                        "Ollama · qwen", "custom"]
    assert ProviderModel._display("ollama-milmmt") == "Ollama · milmmt"  # legacy alias


def _local_stamp(year, month, day, hour, minute):
    return time.mktime((year, month, day, hour, minute, 0, 0, 0, -1))


def test_history_time_is_english_and_stable_across_locales():
    """The UI is English: month names must not follow LC_TIME (e.g. "Kas")."""
    from crescent.ui.models import format_history_time

    now = _local_stamp(2026, 11, 19, 12, 0)
    assert format_history_time(_local_stamp(2026, 11, 19, 3, 46), now) == "03:46"
    assert format_history_time(_local_stamp(2026, 9, 9, 3, 46), now) == "Sep 09, 03:46"
    assert format_history_time(_local_stamp(2000, 9, 9, 3, 46), now) == "2000-09-09 03:46"
