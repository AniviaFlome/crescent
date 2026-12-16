"""Task 3.2: provider-instance draft UI wiring, cache controls, active chain."""
from __future__ import annotations

import json
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

from crescent.config import AppConfig, ProviderConfig
from crescent.translate.cache import TranslationCache
from crescent.ui.models import ProviderModel


def _skip_ocr_model_download(monkeypatch) -> None:
    import crescent.pipeline as pipeline_mod

    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))


def _wait_until(predicate, timeout_ms: int = 4000) -> bool:
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    waited = 0
    while waited < timeout_ms:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        QTest.qWait(20)
        waited += 20
    return bool(predicate())


def test_provider_card_key_actions_use_scalar_slots_for_stable_qt():
    card = (
        ROOT / "src" / "crescent" / "ui" / "qml" / "components"
        / "ProviderInstanceCard.qml"
    ).read_text(encoding="utf-8")
    assert "App.addProviderKey(root.rowIndex)" in card
    assert "App.removeProviderKey(root.rowIndex, keyIdx)" in card
    assert "App.setProviderKey(root.rowIndex, keyRow.keyIndex, text)" in card
    # Passing JS arrays into the QVariant slot is a no-op on Qt 6.10.
    assert "App.setProviderKeys(" not in card


def test_provider_model_instance_metadata_editing(qapp):
    model = ProviderModel([])
    assert model.names == []
    assert model.addInstance(ProviderConfig(
        name="work-llm", type="openai-compat",
        endpoint="https://llm.example/v1", model="gpt-x",
        keys=["key-one"], options={"temperature": 0.25}))
    assert not model.addInstance(ProviderConfig(
        name="work-llm", type="google"))
    assert model.uniqueName("work-llm") == "work-llm-2"
    assert model.addInstance(ProviderConfig(
        name="off-deepl", type="deepl", enabled=False, keys=["secret"]))
    assert model.names == ["work-llm", "off-deepl"]
    assert model.enabledNames == ["work-llm"]

    idx = model.index(0, 0)
    assert model.data(idx, ProviderModel.ProviderTypeRole) == "openai-compat"
    assert model.data(idx, ProviderModel.EndpointRole) == "https://llm.example/v1"
    assert model.data(idx, ProviderModel.ModelNameRole) == "gpt-x"
    assert model.data(idx, ProviderModel.KeysRole) == ["key-one"]
    assert model.data(idx, ProviderModel.KeyCountRole) == 1
    assert model.data(idx, ProviderModel.OptionsRole) == {"temperature": 0.25}

    assert model.setField(0, "model", "gpt-y")
    assert model.setField(0, "endpoint", "https://draft.example/v1")
    assert not model.setField(0, "name", "off-deepl")      # duplicate rejected
    assert not model.setField(0, "name", "")               # empty rejected
    assert model.setField(0, "name", "primary-llm")
    assert model.names == ["primary-llm", "off-deepl"]

    assert model.setKeys(0, "k1\nk2")
    assert model.data(idx, ProviderModel.KeysRole) == ["k1", "k2"]
    assert model.addKey(0, "k3") == 2
    assert model.setKey(0, 1, "k2b")
    assert model.removeKey(0, 0)
    assert model.data(idx, ProviderModel.KeysRole) == ["k2b", "k3"]

    assert not model.setOption(0, "max_tokens", "not-a-number")
    assert model.setOption(0, "max_tokens", "256")
    assert model.setOption(0, "temperature", "0.4")
    assert model.setOption(0, "prompt_template", "T:{sentence}")
    cfg = model.instanceAt(0)
    assert cfg.options["max_tokens"] == 256
    assert cfg.options["temperature"] == pytest.approx(0.4)
    assert model.setOption(0, "prompt_template", "")
    assert "prompt_template" not in model.instanceAt(0).options

    # Disabled instances survive conversion, and status updates are preserved.
    model.setStatus("off-deepl", "down", "missing key")
    configs = model.toConfigs()
    assert [p.name for p in configs] == ["primary-llm", "off-deepl"]
    assert configs[1].enabled is False
    assert configs[1].keys == ["secret"]
    model.setInstances(configs)
    assert model.names == ["primary-llm", "off-deepl"]
    assert model.data(model.index(1, 0), ProviderModel.StatusRole) == "down"


def test_provider_instance_draft_save_revert_and_secrets(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    _skip_ocr_model_download(monkeypatch)
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        assert ctrl.addProviderInstance("deepl", "deepl-backup") == "deepl-backup"
        ctrl.setProviderKeys(1, ["backup-secret"])
        ctrl.setProviderEnabled(1, False)

        assert ctrl.addProviderInstance("openai-compat", "work-llm") == "work-llm"
        work_idx = ctrl.providerNames.index("work-llm")
        assert ctrl.setProviderField(work_idx, "endpoint", "https://llm.example/v1")
        assert ctrl.setProviderField(work_idx, "model", "gpt-test")
        assert ctrl.setProviderKeys(work_idx, ["key-one", "key-two"])
        assert ctrl.setProviderOption(work_idx, "temperature", "0.3")
        assert ctrl.setProviderOption(work_idx, "max_tokens", "256")

        assert ctrl.addProviderInstance("ollama", "local-ollama") == "local-ollama"
        local_idx = ctrl.providerNames.index("local-ollama")
        assert ctrl.setProviderField(local_idx, "endpoint", "http://local:11434")
        assert ctrl.setProviderField(local_idx, "model", "qwen2.5:7b")
        assert ctrl.setProviderOption(local_idx, "num_predict", "128")

        # Reorder the local instance above the disabled backup.
        assert ctrl.providerNames == [
            "google", "deepl-backup", "work-llm", "local-ollama"]
        ctrl.moveProviderUp(local_idx)
        assert ctrl.providerNames == [
            "google", "deepl-backup", "local-ollama", "work-llm"]
        assert ctrl.enabledProviderNames == ["google", "local-ollama", "work-llm"]
        assert ctrl.settings.dirty
        # Nothing applies before Save.
        assert [p.name for p in ctrl.cfg.providers] == ["google"]
        assert [entry["name"] for entry in ctrl.activeChain] == ["google"]

        # Individual provider testing uses the draft instance fields/options.
        requests, drafts, hosts = [], [], []
        ctrl.providerCheckRequested.disconnect()
        ctrl.providerCheckRequested.connect(lambda *a: requests.append(a))
        ctrl.providerDraftProviders.connect(lambda p: drafts.append(p))
        ctrl.ollamaModelsRequested.disconnect()
        ctrl.ollamaModelsRequested.connect(hosts.append)

        work_idx = ctrl.providerNames.index("work-llm")
        local_idx = ctrl.providerNames.index("local-ollama")
        ctrl.testProvider("work-llm")
        assert requests[-1] == (
            "work-llm", "https://llm.example/v1", "gpt-test", "key-one")
        assert any(p["name"] == "work-llm" and p["options"]["temperature"] == 0.3
                   for p in drafts[-1])
        ctrl.testProvider("local-ollama")
        assert requests[-1] == (
            "local-ollama", "http://local:11434", "qwen2.5:7b", "")
        ctrl.testProvider("deepl-backup")
        assert requests[-1] == ("deepl-backup", "", "", "backup-secret")
        ctrl.refreshOllamaModelsForRow(local_idx)
        assert hosts[-1] == "http://local:11434"
        ctrl._on_provider_status("work-llm", True, "OK · key-one echoed")

        ctrl.saveSettings()
        assert not ctrl.settings.dirty
        assert [p.name for p in ctrl.cfg.providers] == [
            "google", "deepl-backup", "local-ollama", "work-llm"]
        saved_providers = {p.name: p for p in ctrl.cfg.providers}
        assert saved_providers["deepl-backup"].enabled is False
        assert saved_providers["deepl-backup"].keys == ["backup-secret"]
        work = saved_providers["work-llm"]
        assert work.endpoint == "https://llm.example/v1"
        assert work.model == "gpt-test"
        assert work.keys == ["key-one", "key-two"]
        assert work.options["temperature"] == pytest.approx(0.3)
        assert work.options["max_tokens"] == 256
        assert saved_providers["local-ollama"].options["num_predict"] == 128
        assert ctrl.cfg.translators == ["google", "local-ollama", "work-llm"]

        raw = (tmp_path / "cfg" / "crescent" / "config.json").read_text(
            encoding="utf-8")
        for secret in ("backup-secret", "key-one", "key-two"):
            assert secret not in raw
        raw_cfg = json.loads(raw)
        for provider in raw_cfg["providers"]:
            for key in provider.get("keys") or []:
                assert key.startswith("enc:v1:")

        reloaded = AppConfig.load()
        by_name = {p.name: p for p in reloaded.providers}
        assert by_name["deepl-backup"].enabled is False
        assert by_name["deepl-backup"].keys == ["backup-secret"]
        assert by_name["work-llm"].keys == ["key-one", "key-two"]

        chain = ctrl.activeChain
        assert [entry["name"] for entry in chain] == [
            "google", "local-ollama", "work-llm"]
        assert chain[2]["type"] == "openai-compat"
        assert chain[2]["model"] == "gpt-test"
        assert "key-one" not in json.dumps(chain)
        assert "local-ollama" in ctrl.activeChainText

        diagnostics = ctrl.diagnosticsReport
        assert "Active chain (applied)" in diagnostics
        assert "work-llm" in diagnostics
        assert "Translation cache:" in diagnostics
        for secret in ("backup-secret", "key-one", "key-two"):
            assert secret not in diagnostics
        # Provider test details are redacted before they reach Diagnostics.
        assert "key-one" not in ctrl.providerTestResults["work-llm"]["detail"]

        # Unsaved edits + revert restore disabled entries, keys and options.
        ctrl.setProviderField(work_idx, "model", "draft-model")
        ctrl.setProviderOption(local_idx, "num_predict", "999")
        ctrl.addProviderInstance("deepl", "temp-deepl")
        assert ctrl.settings.dirty
        ctrl.revertSettings()
        assert not ctrl.settings.dirty
        assert ctrl.providerNames == [
            "google", "deepl-backup", "local-ollama", "work-llm"]
        models = {ctrl.providerNames[i]: ctrl._providers.instanceAt(i)
                  for i in range(ctrl.providers.count)}
        assert models["deepl-backup"].enabled is False
        assert models["deepl-backup"].keys == ["backup-secret"]
        assert models["work-llm"].model == "gpt-test"
        assert models["local-ollama"].options["num_predict"] == 128
    finally:
        ctrl.shutdown()


def test_provider_test_snapshots_redaction_rename_remove_and_ollama_type(
        qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    _skip_ocr_model_download(monkeypatch)
    cfg = AppConfig(providers=[
        ProviderConfig(
            name="local-ollama", type="ollama",
            endpoint="http://old:11434", model="m1",
            options={"num_predict": 64}),
        ProviderConfig(
            name="work-llm", type="openai-compat",
            endpoint="https://work.example/v1", model="work-model",
            keys=["saved-work-secret"]),
        ProviderConfig(
            name="ollama-router", type="openai-compat",
            endpoint="https://router.example/v1", model="router-model",
            keys=["router-secret"]),
        ProviderConfig(name="deepl-one", type="deepl", keys=["deepl-secret"]),
        ProviderConfig(
            name="openai-compat", type="openai-compat",
            endpoint="https://base.example/v1", model="base-model",
            keys=["saved-openai-secret"]),
        ProviderConfig(name="google", type="google"),
    ])
    cfg.save()

    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    ctrl.providerCheckRequested.disconnect()
    toasts: list[str] = []
    ctrl.toastRequested.connect(toasts.append)
    try:
        # In-flight test captures old draft key; editing it before the response
        # still redacts both old and new credentials everywhere.
        work_idx = ctrl.providerNames.index("work-llm")
        ctrl.setProviderKeys(work_idx, ["draft-old-secret"])
        ctrl.testProvider("work-llm")
        ctrl.setProviderKeys(work_idx, ["new-secret"])
        ctrl._on_provider_status(
            "work-llm", False,
            "auth failed: draft-old-secret / new-secret / saved-work-secret")
        detail = ctrl.providerTestResults["work-llm"]["detail"]
        row = ctrl._providers.index(work_idx, 0)
        row_detail = ctrl._providers.data(row, ProviderModel.DetailRole)
        for secret in ("draft-old-secret", "new-secret", "saved-work-secret"):
            assert secret not in detail
            assert secret not in row_detail
            assert secret not in toasts[-1]
            assert secret not in ctrl.diagnosticsReport

        # Draft legacy flat secrets are included in the snapshot as well, and
        # an OpenAI-compatible instance named "ollama-router" must not touch
        # the global Ollama status.
        ctrl.settings.setValue("openai_api_key", "flat-draft-secret")
        ctrl._ollama_status = "unknown"
        ctrl.testProvider("ollama-router")
        ctrl.settings.setValue("openai_api_key", "changed-flat-secret")
        ctrl._on_provider_status(
            "ollama-router", True,
            "OK flat-draft-secret changed-flat-secret")
        router_detail = ctrl.providerTestResults["ollama-router"]["detail"]
        assert "flat-draft-secret" not in router_detail
        assert "changed-flat-secret" not in router_detail
        assert ctrl._ollama_status == "unknown"

        # A genuine Ollama-typed instance still updates global Ollama status.
        ctrl.testProvider("local-ollama")
        ctrl._on_provider_status("local-ollama", True, "OK ready")
        assert ctrl._ollama_status == "ready"

        # Reverting to saved config before the response still uses the
        # in-flight snapshot so the old draft key cannot leak.
        work_idx = ctrl.providerNames.index("work-llm")
        ctrl.setProviderKeys(work_idx, ["reverted-away-secret"])
        ctrl.testProvider("work-llm")
        ctrl.revertSettings()
        ctrl._on_provider_status(
            "work-llm", False, "echo reverted-away-secret")
        reverted_detail = ctrl.providerTestResults["work-llm"]["detail"]
        assert "reverted-away-secret" not in reverted_detail
        work_idx = ctrl.providerNames.index("work-llm")
        assert ctrl._providers.data(
            ctrl._providers.index(work_idx, 0),
            ProviderModel.StatusRole) == "down"

        # Renaming while a test is in flight resets the card status and drops
        # the stale response instead of leaving a stuck "checking" row.
        deepl_idx = ctrl.providerNames.index("deepl-one")
        ctrl.testProvider("deepl-one")
        assert ctrl._providers.data(
            ctrl._providers.index(deepl_idx, 0),
            ProviderModel.StatusRole) == "checking"
        assert ctrl.setProviderField(deepl_idx, "name", "deepl-renamed")
        assert ctrl._providers.data(
            ctrl._providers.index(deepl_idx, 0),
            ProviderModel.StatusRole) == "not tested"
        assert "deepl-one" not in ctrl.providerTestResults
        toasts_before = len(toasts)
        ctrl._on_provider_status("deepl-one", True, "OK old name")
        assert "deepl-one" not in ctrl.providerTestResults
        assert len(toasts) == toasts_before
        assert ctrl._providers.data(
            ctrl._providers.index(deepl_idx, 0),
            ProviderModel.StatusRole) == "not tested"

        # Removing while a test is in flight prunes results and drops the late
        # response without reviving a stale entry.
        ctrl.testProvider("deepl-renamed")
        assert ctrl._providers.data(
            ctrl._providers.index(deepl_idx, 0),
            ProviderModel.StatusRole) == "checking"
        ctrl.removeProvider(deepl_idx)
        assert "deepl-renamed" not in ctrl.providerNames
        assert "deepl-renamed" not in ctrl.providerTestResults
        toasts_before = len(toasts)
        ctrl._on_provider_status("deepl-renamed", False, "late failure")
        assert "deepl-renamed" not in ctrl.providerTestResults
        assert len(toasts) == toasts_before

        # Changing provider type while a test is in flight cancels the old
        # response too, resetting the row and pruning the stale result.
        router_idx = ctrl.providerNames.index("ollama-router")
        ctrl.testProvider("ollama-router")
        assert ctrl._providers.data(
            ctrl._providers.index(router_idx, 0),
            ProviderModel.StatusRole) == "checking"
        assert ctrl.setProviderField(router_idx, "type", "google")
        assert ctrl._providers.data(
            ctrl._providers.index(router_idx, 0),
            ProviderModel.StatusRole) == "not tested"
        assert "ollama-router" not in ctrl.providerTestResults
        toasts_before = len(toasts)
        ctrl._on_provider_status("ollama-router", True, "OK old type")
        assert "ollama-router" not in ctrl.providerTestResults
        assert len(toasts) == toasts_before
        assert ctrl._providers.data(
            ctrl._providers.index(router_idx, 0),
            ProviderModel.StatusRole) == "not tested"

        # Mixed legacy flat edits + chain edits survive one save together.
        ctrl.settings.setValue("ollama_host", "http://new:11434")
        ctrl.setProviderEnabled(ctrl.providerNames.index("google"), False)
        ctrl.moveProviderUp(ctrl.providerNames.index("ollama-router"))
        ctrl.settings.setValue("llm_system_prompt", "Mixed prompt")
        ctrl.saveSettings()

        loaded = AppConfig.load()
        by_name = {p.name: p for p in loaded.providers}
        assert by_name["local-ollama"].endpoint == "http://new:11434"
        assert by_name["local-ollama"].options["num_predict"] == 64
        assert by_name["openai-compat"].options.get("system_prompt") == "Mixed prompt"
        assert loaded.ollama_host == "http://new:11434"
        assert loaded.llm_system_prompt == "Mixed prompt"
        assert "deepl-one" not in by_name
        assert loaded.deepl_api_key == ""

        # Resetting defaults cancels pending provider tests for removed rows.
        local_idx = ctrl.providerNames.index("local-ollama")
        ctrl.testProvider("local-ollama")
        assert ctrl._providers.data(
            ctrl._providers.index(local_idx, 0),
            ProviderModel.StatusRole) == "checking"
        ctrl.resetSettingsToDefaults()
        assert ctrl.providerNames == ["google"]
        assert ctrl._providers.data(
            ctrl._providers.index(0, 0),
            ProviderModel.StatusRole) == "not tested"
        assert "local-ollama" not in ctrl.providerTestResults
        toasts_before = len(toasts)
        ctrl._on_provider_status("local-ollama", True, "late after reset")
        assert "local-ollama" not in ctrl.providerTestResults
        assert len(toasts) == toasts_before
        assert ctrl._providers.data(
            ctrl._providers.index(0, 0),
            ProviderModel.StatusRole) == "not tested"
    finally:
        ctrl.shutdown()


def test_removing_only_deepl_or_openai_clears_flat_projections(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    with_secrets = AppConfig(providers=[
        ProviderConfig(
            name="deepl-main", type="deepl", keys=["deepl-delete-secret"]),
        ProviderConfig(
            name="llm-main", type="openai-compat",
            endpoint="https://delete.example/v1", model="delete-model",
            keys=["openai-delete-secret"]),
        ProviderConfig(name="google", type="google"),
    ])
    with_secrets.save()
    assert with_secrets.deepl_api_key == "deepl-delete-secret"
    assert with_secrets.openai_api_key == "openai-delete-secret"

    from crescent.ui.editors import SettingsEditor

    google_dict = next(
        p.to_dict() for p in with_secrets.providers if p.name == "google")
    editor = SettingsEditor(with_secrets)
    editor.setProviderInstances([google_dict])
    assert editor.values["deepl_api_key"] == ""
    assert editor.values["openai_api_key"] == ""
    assert editor.values["openai_endpoint"] == "https://api.openai.com/v1"
    assert editor.values["openai_model"] == ""
    editor.save()
    loaded = AppConfig.load()
    assert [p.name for p in loaded.providers] == ["google"]
    assert loaded.deepl_api_key == ""
    assert loaded.openai_api_key == ""
    assert loaded.openai_model == ""
    assert loaded.openai_endpoint == "https://api.openai.com/v1"
    raw_text = (tmp_path / "cfg" / "crescent" / "config.json").read_text(
        encoding="utf-8")
    assert "deepl-delete-secret" not in raw_text
    assert "openai-delete-secret" not in raw_text
    raw = json.loads(raw_text)
    assert raw["deepl_api_key"] == ""
    assert raw["openai_api_key"] == ""
    assert raw["openai_model"] == ""

    # Direct provider-list draft replacement also clears stale projections.
    with_secrets.save()
    editor2 = SettingsEditor(AppConfig.load())
    editor2.setValue("providers", [google_dict])
    editor2.save()
    loaded2 = AppConfig.load()
    assert loaded2.deepl_api_key == ""
    assert loaded2.openai_api_key == ""
    assert loaded2.openai_model == ""


def test_worker_draft_instance_options_reach_translator(monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from crescent.translate.base import TranslateResult
    from crescent.ui.worker import PipelineWorker

    worker = PipelineWorker(wayland=False)
    worker.cfg = AppConfig()
    worker.setProviderDraft([
        ProviderConfig(
            name="work-llm", type="openai-compat",
            endpoint="https://llm.example/v1", model="gpt-x",
            keys=["key-1"],
            options={
                "temperature": 0.3,
                "max_tokens": 222,
                "system_prompt": "Be brief.",
            }).to_dict(),
        ProviderConfig(
            name="local-ollama", type="ollama-generic",
            endpoint="http://ol.example:11434", model="qwen",
            options={"num_predict": 111}).to_dict(),
    ])
    statuses: list[tuple] = []
    worker.providerStatus.connect(lambda *args: statuses.append(args))
    calls: list[tuple] = []

    class FakeOpenAI:
        def __init__(self, **kwargs):
            calls.append(("openai", kwargs))

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult("ok", "openai-compat")

    class FakeOllama:
        def __init__(self, **kwargs):
            calls.append(("ollama", kwargs))

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult("ok", "ollama-generic")

    monkeypatch.setattr(
        "crescent.translate.openai_compat.OpenAICompatTranslator", FakeOpenAI)
    monkeypatch.setattr(
        "crescent.translate.ollama.OllamaGenericTranslator", FakeOllama)

    worker.checkProvider("work-llm", "", "", "")
    kind, kwargs = calls[-1]
    assert kind == "openai"
    assert kwargs["endpoint"] == "https://llm.example/v1"
    assert kwargs["model"] == "gpt-x"
    assert kwargs["keys"] == ["key-1"]
    assert kwargs["temperature"] == pytest.approx(0.3)
    assert kwargs["max_tokens"] == 222
    assert kwargs["system_prompt"] == "Be brief."
    assert statuses[-1][0] == "work-llm" and statuses[-1][1] is True

    worker.checkProvider("local-ollama", "", "", "")
    kind, kwargs = calls[-1]
    assert kind == "ollama"
    assert kwargs["host"] == "http://ol.example:11434"
    assert kwargs["model"] == "qwen"
    assert kwargs["num_predict"] == 111
    assert statuses[-1][0] == "local-ollama" and statuses[-1][1] is True


def test_worker_cache_stats_clear_and_disabled(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    from crescent.ui.worker import PipelineWorker

    cache = TranslationCache(tmp_path / "cache")
    try:
        cache.put("p", "Japanese", "English", "hello", "world")
        cache.put("p", "Japanese", "English", "bye", "goodbye")
        worker = PipelineWorker(wayland=False)
        worker.cfg = AppConfig(use_trans_cache=True)
        worker.pipeline = types.SimpleNamespace(
            chain=types.SimpleNamespace(cache=cache, use_cache=True))
        stats, cleared = [], []
        worker.cacheStatsReady.connect(lambda rid, s: stats.append((rid, s)))
        worker.cacheClearReady.connect(
            lambda rid, ok, msg, s: cleared.append((rid, ok, msg, s)))

        worker.cacheStats(7)
        rid, snap = stats[-1]
        assert rid == 7
        assert snap["enabled"] is True and snap["available"] is True
        assert snap["status"] == "ready"
        assert snap["memory_entries"] == 2
        assert snap["disk_entries"] == 2

        worker.clearCache(8)
        rid, ok, message, after = cleared[-1]
        assert rid == 8 and ok is True
        assert "cleared" in message.lower()
        assert after["enabled"] is True
        assert after["memory_entries"] == 0
        assert after["disk_entries"] == 0
        assert cache.get("p", "Japanese", "English", "hello") is None
    finally:
        cache.close()


def test_worker_cache_disabled_is_graceful(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from crescent.ui.worker import PipelineWorker

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "empty-cache"))
    worker = PipelineWorker(wayland=False)
    worker.cfg = AppConfig(use_trans_cache=False)
    worker.pipeline = types.SimpleNamespace(
        chain=types.SimpleNamespace(cache=None, use_cache=False))
    stats, cleared = [], []
    worker.cacheStatsReady.connect(lambda rid, s: stats.append((rid, s)))
    worker.cacheClearReady.connect(
        lambda rid, ok, msg, s: cleared.append((rid, ok, msg, s)))

    worker.cacheStats(1)
    snap = stats[-1][1]
    assert snap["enabled"] is False
    assert snap["available"] is False
    assert snap["status"] == "disabled"
    assert snap["memory_entries"] == 0
    assert snap["disk_entries"] is None

    worker.clearCache(2)
    rid, ok, message, after = cleared[-1]
    assert rid == 2 and ok is True
    assert "disabled" in message.lower()
    assert after["status"] == "disabled"


def test_controller_cache_stats_and_clear_through_worker(
        qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cachehome"))
    _skip_ocr_model_download(monkeypatch)
    cache_dir = tmp_path / "cachehome" / "crescent"
    cache_dir.mkdir(parents=True)
    seed = TranslationCache(cache_dir)
    seed.put("p", "Japanese", "English", "seed", "seeded")
    seed.close()

    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        assert _wait_until(
            lambda: ctrl.cacheStats.get("available") is True
            and ctrl.cacheStats.get("disk_entries") == 1)
        assert ctrl.cacheStats["status"] == "ready"
        assert "Translation cache:" in ctrl.diagnosticsReport

        toasts = []
        ctrl.toastRequested.connect(toasts.append)

        # Stale/out-of-order request ids must be ignored for both stats and
        # clear results.
        before_stats = dict(ctrl.cacheStats)
        stale_stats = dict(before_stats)
        stale_stats["memory_entries"] = 777
        ctrl._on_cache_stats(ctrl._cache_stats_id - 1, stale_stats)
        ctrl._on_cache_stats(ctrl._cache_stats_id + 3, stale_stats)
        assert ctrl.cacheStats == before_stats
        ctrl._cache_clear_id = 50
        ctrl._cache_clearing = True
        ctrl._on_cache_cleared(49, True, "stale clear", stale_stats)
        assert ctrl.cacheClearing is True
        ctrl._on_cache_cleared(50, True, "accepted clear", before_stats)
        assert ctrl.cacheClearing is False
        assert toasts[-1] == "accepted clear"

        ctrl.clearTranslationCache()
        assert ctrl.cacheClearing is True
        assert _wait_until(lambda: not ctrl.cacheClearing)
        assert ctrl.cacheStats["memory_entries"] == 0
        assert ctrl.cacheStats["disk_entries"] == 0
        assert any("cleared" in t.lower() for t in toasts)

        # Disabling the cache updates stats after Save and stays graceful.
        ctrl.settings.setValue("use_trans_cache", False)
        ctrl.saveSettings()
        assert _wait_until(
            lambda: ctrl.cacheStats.get("status") == "disabled"
            and ctrl.cacheStats.get("enabled") is False)
        assert ctrl.cacheStats["available"] is False
        ctrl.clearTranslationCache()
        assert _wait_until(lambda: not ctrl.cacheClearing)
        assert any("cache" in t.lower() for t in toasts[-2:])

        # Late worker results after shutdown are dropped too.
        stats_before_shutdown = dict(ctrl.cacheStats)
        toasts_before_shutdown = len(toasts)
        ctrl.shutdown()
        late = dict(stats_before_shutdown)
        late["memory_entries"] = 999
        ctrl._on_cache_stats(ctrl._cache_stats_id, late)
        ctrl._on_cache_cleared(ctrl._cache_clear_id, True, "late clear", late)
        assert ctrl.cacheStats == stats_before_shutdown
        assert len(toasts) == toasts_before_shutdown
    finally:
        ctrl.shutdown()


def test_active_chain_and_provider_warnings_in_controller_diagnostics(
        qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    cfg_home = tmp_path / "cfg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg_home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    _skip_ocr_model_download(monkeypatch)
    cfg_dir = cfg_home / "crescent"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.json").write_text(json.dumps({
        "config_version": 2,
        "translators": ["google", "work-llm"],
        "providers": [
            {"name": "google", "type": "google", "enabled": True},
            {
                "name": "work-llm", "type": "openai-compat", "enabled": True,
                "endpoint": "https://llm.example/v1", "model": "gpt-x",
                "keys": ["wire-secret-key"], "future_field": True,
            },
            {
                "name": "off-deepl", "type": "deepl", "enabled": False,
                "keys": ["other-wire-secret"],
            },
        ],
    }), encoding="utf-8")

    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        chain = ctrl.activeChain
        assert [entry["name"] for entry in chain] == ["google", "work-llm"]
        assert chain[1]["type"] == "openai-compat"
        assert chain[1]["model"] == "gpt-x"
        assert "wire-secret-key" not in json.dumps(chain)
        assert "other-wire-secret" not in json.dumps(chain)
        assert "work-llm" in ctrl.activeChainText

        diag = ctrl.diagnosticsReport
        assert "Active chain (applied)" in diag
        assert "1. google" in diag
        assert "2. work-llm" in diag
        assert "Provider migration/fallback warnings" in diag
        assert "future_field" in diag
        assert "wire-secret-key" not in diag
        assert "other-wire-secret" not in diag
        assert "Translation cache:" in diag
        assert ctrl.providerDiagnostics
        assert any("future_field" in warning
                   for warning in ctrl.providerDiagnostics)

        # Draft edits are visible in Settings but not in the applied chain.
        work_idx = ctrl.providerNames.index("work-llm")
        ctrl.setProviderField(work_idx, "model", "draft-model")
        assert ctrl.settings.dirty
        assert ctrl.activeChain[1]["model"] == "gpt-x"
        ctrl.refreshDiagnostics()
        assert "Settings draft: unsaved changes (not applied)" in ctrl.diagnosticsReport
        assert "draft-model" not in ctrl.activeChainText

        ctrl.providerCheckRequested.disconnect()
        ctrl.testProvider("work-llm")
        ctrl._on_provider_status(
            "work-llm", False, "upstream rejected wire-secret-key")
        assert "wire-secret-key" not in ctrl.diagnosticsReport
        assert "wire-secret-key" not in ctrl.providerTestResults["work-llm"]["detail"]
    finally:
        ctrl.shutdown()
