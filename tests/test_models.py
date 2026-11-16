"""Qt models: history, filter, profiles, provider chain."""
import time

import pytest

from crescent.config import Profile, Region
from crescent.history import History, HistoryEntry
from crescent.ui.models import (HistoryFilterModel, HistoryModel,
                               ProfileListModel, ProviderModel)


@pytest.fixture
def history_model(qapp):
    model = HistoryModel(History(limit=10))
    model.add("こんにちは", "Hello", "google", "rapid")
    model.add("さようなら", "Goodbye", "deepl", "manga")
    return model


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
    assert set(history_model.roleNames().values()) == {
        b"src", b"dst", b"provider", b"engine", b"time", b"timestamp", b"index"}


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


def test_profile_list_model(qapp, tmp_path, monkeypatch):
    import crescent.config as config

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
