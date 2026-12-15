"""Named provider-instance configuration, migration, cache identity and wiring."""
from __future__ import annotations

import json
import types
import zipfile

import pytest

from crescent import config
from crescent.config import (
    AppConfig,
    Profile,
    ProviderConfig,
    _is_provider_secret_key,
)
from crescent.pipeline import (
    TranslationPipeline,
    build_chain_from_config,
)
from crescent.translate.base import TranslateResult
from crescent.translate.cache import TranslationCache
from crescent.translate.chain import (
    TranslatorChain,
    UnsupportedProviderTranslator,
)


@pytest.fixture
def cfg_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path / "profiles")
    return tmp_path


def _write_config(cfg_dir, data):
    (cfg_dir / "config.json").write_text(json.dumps(data), encoding="utf-8")


def test_default_config_has_named_google_instance():
    cfg = AppConfig()
    assert cfg.translators == ["google"]
    assert [p.name for p in cfg.providers] == ["google"]
    assert cfg.providers[0].type == "google"
    assert cfg.providers[0].enabled is True
    assert cfg.provider_diagnostics == []


def test_legacy_flat_config_migrates_ordered_instances_without_loss(cfg_dir):
    _write_config(cfg_dir, {
        "config_version": 2,
        "translators": ["deepl", "google", "ollama:qwen2.5:7b", "openai-compat"],
        "deepl_api_key": "deepl-secret-key",
        "ollama_host": "http://ollama.test:11434",
        "ollama_model": "llama3:8b",
        "ollama_num_predict": 256,
        "openai_endpoint": "https://llm.test/v1",
        "openai_api_key": "openai-secret-key",
        "openai_model": "gpt-test",
        "libre_host": "http://libre.test:5000",
        "lingva_host": "https://lingva.test",
        "llm_system_prompt": "Translate tersely.",
    })
    cfg = AppConfig.load()
    assert cfg.translators == ["deepl", "google", "ollama", "openai-compat"]
    assert [p.name for p in cfg.providers] == [
        "deepl", "google", "ollama", "openai-compat"]
    assert [p.type for p in cfg.providers] == [
        "deepl", "google", "ollama", "openai-compat"]
    deepl, google, ollama, openai = cfg.providers
    assert deepl.keys == ["deepl-secret-key"]
    assert google.keys == []
    assert ollama.endpoint == "http://ollama.test:11434"
    assert ollama.model == "qwen2.5:7b"  # alias suffix preserved over flat model
    assert ollama.options["num_predict"] == 256
    assert ollama.options["system_prompt"] == "Translate tersely."
    assert openai.endpoint == "https://llm.test/v1"
    assert openai.model == "gpt-test"
    assert openai.keys == ["openai-secret-key"]
    assert openai.options["system_prompt"] == "Translate tersely."
    assert cfg.deepl_api_key == "deepl-secret-key"
    assert cfg.ollama_host == "http://ollama.test:11434"

    cfg.save()
    raw = json.loads((cfg_dir / "config.json").read_text(encoding="utf-8"))
    assert raw["providers"][0]["keys"][0].startswith("enc:v1:")
    assert "deepl-secret-key" not in json.dumps(raw)
    assert "openai-secret-key" not in json.dumps(raw)
    assert raw["deepl_api_key"].startswith("enc:v1:")
    assert raw["openai_api_key"].startswith("enc:v1:")

    reloaded = AppConfig.load()
    assert [p.to_dict() for p in reloaded.providers] == [
        p.to_dict() for p in cfg.providers]
    assert reloaded.translators == cfg.translators
    assert reloaded.deepl_api_key == "deepl-secret-key"
    assert reloaded.openai_api_key == "openai-secret-key"
    assert reloaded.provider_diagnostics == []

    # Saving/reloading again must not duplicate or re-migrate instances.
    reloaded.save()
    again = AppConfig.load()
    assert [p.name for p in again.providers] == [
        "deepl", "google", "ollama", "openai-compat"]


def test_legacy_config_from_dict_migrates_and_encrypted_roundtrip(cfg_dir):
    pytest.importorskip("cryptography")
    cfg = AppConfig.from_dict({
        "translators": ["google", "deepl"],
        "deepl_api_key": "legacy-deepl-key",
    })
    assert [p.name for p in cfg.providers] == ["google", "deepl"]
    assert cfg.providers[1].keys == ["legacy-deepl-key"]

    # from_dict also understands already-encrypted provider payloads.
    provider_cfg = AppConfig(providers=[
        ProviderConfig(name="main", type="openai-compat",
                       endpoint="https://api.example/v1", model="m",
                       keys=["k-one", "k-two"]),
    ])
    provider_cfg.save()
    raw = json.loads((cfg_dir / "config.json").read_text(encoding="utf-8"))
    loaded = AppConfig.from_dict(raw)
    assert loaded.providers[0].name == "main"
    assert loaded.providers[0].keys == ["k-one", "k-two"]


def test_multiple_keys_and_disabled_instances_roundtrip_encrypted(cfg_dir):
    pytest.importorskip("cryptography")
    cfg = AppConfig(providers=[
        ProviderConfig(
            name="primary-llm", type="openai-compat",
            endpoint="https://one.example/v1", model="model-a",
            keys=["secret-key-one", "secret-key-two"],
            options={"temperature": 0.25, "max_tokens": 321,
                     "prompt_template": "T:{sentence}",
                     "api_key": "nested-option-secret",
                     "headers": {"api_key": "nested-header-secret"}},
        ),
        ProviderConfig(
            name="backup-llm", type="openai-compat", enabled=False,
            endpoint="https://two.example/v1", model="model-b",
            keys=["secret-key-three"],
        ),
    ])
    assert cfg.translators == ["primary-llm"]
    cfg.save()
    raw_text = (cfg_dir / "config.json").read_text(encoding="utf-8")
    raw = json.loads(raw_text)
    for provider in raw["providers"]:
        for key in provider["keys"]:
            assert key.startswith("enc:v1:")
    assert raw["providers"][0]["options"]["api_key"].startswith("enc:v1:")
    assert raw["providers"][0]["options"]["headers"]["api_key"].startswith(
        "enc:v1:")
    for secret in ("secret-key-one", "secret-key-two", "secret-key-three",
                   "nested-option-secret", "nested-header-secret"):
        assert secret not in raw_text

    loaded = AppConfig.load()
    assert [p.name for p in loaded.providers] == ["primary-llm", "backup-llm"]
    assert [p.enabled for p in loaded.providers] == [True, False]
    assert loaded.translators == ["primary-llm"]
    assert loaded.providers[0].keys == ["secret-key-one", "secret-key-two"]
    assert loaded.providers[0].options["temperature"] == 0.25
    assert loaded.providers[0].options["max_tokens"] == 321
    assert loaded.providers[0].options["prompt_template"] == "T:{sentence}"
    assert loaded.providers[0].options["api_key"] == "nested-option-secret"
    assert loaded.providers[0].options["headers"]["api_key"] == "nested-header-secret"
    assert loaded.providers[1].keys == ["secret-key-three"]
    assert loaded.providers[1].enabled is False


def test_unknown_type_and_extra_field_preserved_with_diagnostics(cfg_dir):
    _write_config(cfg_dir, {
        "config_version": 2,
        "translators": ["google", "mystery"],
        "future_top_level": {"x": 1},
        "providers": [
            {"name": "google", "type": "google", "enabled": True},
            {"name": "mystery", "type": "mystery", "endpoint": "http://m:1",
             "model": "m1", "keys": ["unused-key"], "future_flag": True},
        ],
    })
    cfg = AppConfig.load()
    assert [p.name for p in cfg.providers] == ["google", "mystery"]
    mystery = cfg.providers[1]
    assert mystery.type == "mystery"
    assert mystery.endpoint == "http://m:1"
    assert mystery.model == "m1"
    assert mystery.extra["future_flag"] is True
    diagnostics = "\n".join(cfg.provider_diagnostics)
    assert "future_flag" in diagnostics
    assert "mystery" in diagnostics
    assert "'future_top_level'" in diagnostics
    assert "unused-key" not in diagnostics

    chain = TranslatorChain.from_providers([mystery], use_cache=False)
    assert len(chain.translators) == 1
    assert isinstance(chain.translators[0], UnsupportedProviderTranslator)
    out = chain.translate("hello", "English", "Turkish")
    assert out.result is None
    assert any("unsupported provider type 'mystery'" in e for e in out.errors)

    # Unknown extra data survives save/reload and diagnostics re-emit.
    cfg.save()
    again = AppConfig.load()
    assert again.providers[1].extra["future_flag"] is True
    assert any("future_flag" in w for w in again.provider_diagnostics)


def test_malformed_providers_falls_back_to_legacy_flat_settings(cfg_dir):
    _write_config(cfg_dir, {
        "config_version": 2,
        "translators": ["deepl"],
        "deepl_api_key": "key",
        "providers": "not-a-list",
    })
    cfg = AppConfig.load()
    assert cfg.translators == ["deepl"]
    assert [p.type for p in cfg.providers] == ["deepl"]
    assert cfg.providers[0].keys == ["key"]
    assert any("providers" in w for w in cfg.provider_diagnostics)


def test_legacy_save_edits_reconcile_provider_instances(cfg_dir):
    cfg = AppConfig(translators=["google", "deepl"], deepl_api_key="old-key")
    cfg.save()
    loaded = AppConfig.load()
    loaded.deepl_api_key = "new-key"
    loaded.translators = ["deepl", "google"]
    loaded.save()

    again = AppConfig.load()
    assert again.translators == ["deepl", "google"]
    assert [p.name for p in again.providers] == ["deepl", "google"]
    deepl = next(p for p in again.providers if p.type == "deepl")
    assert deepl.keys == ["new-key"]
    assert again.deepl_api_key == "new-key"


def test_removed_translator_name_disables_instance_without_data_loss(cfg_dir):
    cfg = AppConfig(providers=[
        ProviderConfig(name="google", type="google", enabled=True),
        ProviderConfig(name="deepl", type="deepl", enabled=True,
                       keys=["keep-me"]),
    ])
    cfg.translators = ["google"]
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.translators == ["google"]
    assert [p.name for p in loaded.providers] == ["google", "deepl"]
    deepl = next(p for p in loaded.providers if p.name == "deepl")
    assert deepl.enabled is False
    assert deepl.keys == ["keep-me"]


def test_explicit_empty_chain_vs_default_google_contract():
    # Empty instance list preserves legacy default-Google behavior.
    chain = TranslatorChain.from_providers([], use_cache=False)
    assert [t.name for t in chain.translators] == ["google"]
    # Explicit all-disabled instances stay empty and make no external calls.
    chain = TranslatorChain.from_providers([
        ProviderConfig(name="off-a", type="google", enabled=False),
        ProviderConfig(name="off-b", type="deepl", enabled=False),
    ], use_cache=False)
    assert chain.translators == []
    assert TranslationPipeline  # imported contract helper
    out = chain.translate_all("hello", "English", "Turkish")
    assert out.result is None
    assert out.errors == ["no translators configured"]
    single = chain.translate("hello", "English", "Turkish")
    assert single.result is None
    assert single.errors == ["no translators configured"]
    assert single.attempts == []
    assert TranslatorChain([], use_cache=False).translate(
        "hello", "English", "Turkish").errors == ["no translators configured"]


def test_settings_editor_flat_edits_sync_provider_instances(qapp, cfg_dir):
    from crescent.ui.editors import SettingsEditor

    cfg = AppConfig(translators=["google", "deepl"], deepl_api_key="old")
    editor = SettingsEditor(cfg)
    editor.setValue("deepl_api_key", "draft-key")
    editor.setValue("translators", ["deepl", "google"])
    editor.save()
    loaded = AppConfig.load()
    assert loaded.translators == ["deepl", "google"]
    assert [p.name for p in loaded.providers] == ["deepl", "google"]
    deepl = next(p for p in loaded.providers if p.type == "deepl")
    assert deepl.keys == ["draft-key"]
    assert loaded.deepl_api_key == "draft-key"


def test_chain_construction_per_instance_type_options_and_multiple_keys():
    providers = [
        ProviderConfig(
            name="llm-main", type="openai-compat",
            endpoint="https://llm.example/v1", model="gpt-x",
            keys=["key-1", "key-2"],
            options={
                "system_prompt": "Be brief.",
                "prompt_template": "S:{sentence}",
                "temperature": 0.3,
                "max_tokens": 222,
                "timeout": 12.5,
                "game_context": "Inst context",
                "glossary": [{"src": "A", "dst": "B"}],
            },
        ),
        ProviderConfig(
            name="ollama-local", type="ollama-generic",
            endpoint="http://ol.test:11434", model="qwen2.5:7b",
            options={"num_predict": 111, "system_prompt": "Ollama prompt"},
        ),
        ProviderConfig(
            name="deepl-main", type="deepl", keys=["deepl-key"]),
        ProviderConfig(
            name="libre-main", type="libre",
            endpoint="http://libre.test:5000", keys=["libre-key"]),
        ProviderConfig(
            name="lingva-main", type="lingva", endpoint="https://lingva.test"),
        ProviderConfig(
            name="disabled-one", type="google", enabled=False),
    ]
    chain = TranslatorChain.from_providers(providers, use_cache=False,
                                           game_context="Global context",
                                           glossary=[])
    assert [t.provider_instance_id for t in chain.translators] == [
        "llm-main", "ollama-local", "deepl-main", "libre-main", "lingva-main"]
    llm, ollama, deepl, libre, lingva = chain.translators
    assert llm.keys == ["key-1", "key-2"]
    assert llm.endpoint == "https://llm.example/v1"
    assert llm.model == "gpt-x"
    assert llm.system_prompt == "Be brief."
    assert llm.prompt_template == "S:{sentence}"
    assert llm.temperature == pytest.approx(0.3)
    assert llm.max_tokens == 222
    assert llm.timeout == pytest.approx(12.5)
    assert llm.game_context == "Inst context"
    assert llm.glossary == [{"src": "A", "dst": "B"}]
    assert ollama.host == "http://ol.test:11434"
    assert ollama.model == "qwen2.5:7b"
    assert ollama.num_predict == 111
    assert ollama.system_prompt == "Ollama prompt"
    assert deepl.api_key == "deepl-key"
    assert libre.host == "http://libre.test:5000"
    assert libre.api_key == "libre-key"
    assert lingva.host == "https://lingva.test"


def test_legacy_from_names_fallback_and_aliases_still_work():
    assert [t.name for t in TranslatorChain.from_names(
        [], use_cache=False).translators] == ["google"]
    chain = TranslatorChain.from_names(["ollama:qwen2.5:7b"], use_cache=False)
    assert chain.translators[0].name == "ollama-generic"
    assert chain.translators[0].model == "qwen2.5:7b"
    chain = TranslatorChain.from_names(
        ["ollama-translategemma"], ollama_model="qwen2.5:7b", use_cache=False)
    assert chain.translators[0].model == "translategemma:4b"


def test_cache_identity_follows_named_instance_and_preserves_display_label():
    cache = TranslationCache(None)

    def make(name, options):
        return TranslatorChain.from_providers([
            ProviderConfig(name=name, type="google", options=options),
        ], cache=cache, use_cache=True)

    first = make("first", {"tone": "a"})
    second = make("second", {"tone": "a"})
    calls = []

    def patch(chain, tag):
        tr = chain.translators[0]
        def translate(text, src="Japanese", dst="English", context=None):
            calls.append(tag)
            return TranslateResult(tag, TranslatorChain._provider_label(tr))
        tr.translate = translate
        return tr

    tr1 = patch(first, "out-first")
    tr2 = patch(second, "out-second")
    assert TranslatorChain._provider_label(tr1) == "google"
    assert TranslatorChain._provider_label(tr2) == "google"
    assert TranslatorChain._cache_provider(tr1) != TranslatorChain._cache_provider(tr2)
    out1 = first.translate("hello", "English", "Turkish")
    out2 = second.translate("hello", "English", "Turkish")
    assert out1.result.text == "out-first"
    assert out2.result.text == "out-second"
    assert out1.result.provider == out2.result.provider == "google"
    assert calls == ["out-first", "out-second"]
    # Cache hit for the first instance does not call the provider again.
    first.translate("hello", "English", "Turkish")
    assert calls == ["out-first", "out-second"]

    # Same instance name but changed options must miss.
    changed = make("first", {"tone": "b"})
    patch(changed, "out-changed")
    out_changed = changed.translate("hello", "English", "Turkish")
    assert out_changed.result.text == "out-changed"
    assert calls[-1] == "out-changed"

    # Same type/model/endpoint with two different names must not collide.
    ollama_a = TranslatorChain.from_providers([
        ProviderConfig(name="a", type="ollama", endpoint="http://same:11434",
                       model="m"),
    ], use_cache=False).translators[0]
    ollama_b = TranslatorChain.from_providers([
        ProviderConfig(name="b", type="ollama", endpoint="http://same:11434",
                       model="m"),
    ], use_cache=False).translators[0]
    assert TranslatorChain._provider_label(ollama_a) == "ollama-generic:m"
    assert TranslatorChain._provider_label(ollama_b) == "ollama-generic:m"
    assert TranslatorChain._cache_provider(ollama_a) != TranslatorChain._cache_provider(ollama_b)
    cache.close()


def test_cache_identity_is_stable_across_save_and_reload(cfg_dir):
    cfg = AppConfig(providers=[
        ProviderConfig(name="persisted", type="google",
                       options={"temperature": 0.2, "label": "x"}),
    ])
    cfg.save()
    loaded = AppConfig.load()
    a = TranslatorChain.from_providers(cfg.providers, use_cache=False).translators[0]
    b = TranslatorChain.from_providers(loaded.providers, use_cache=False).translators[0]
    assert TranslatorChain._cache_provider(a) == TranslatorChain._cache_provider(b)


def test_pipeline_config_key_tracks_provider_instances_and_builds_from_them():
    profile = Profile(name="p")
    cfg = AppConfig(providers=[
        ProviderConfig(
            name="primary-ollama", type="ollama-generic",
            endpoint="http://one:11434", model="m-one",
            options={"num_predict": 123, "system_prompt": "one"},
        ),
        ProviderConfig(
            name="backup-deepl", type="deepl", enabled=False,
            keys=["backup-key"],
        ),
    ])
    cfg.use_trans_cache = False
    key1 = TranslationPipeline.chain_config_key(cfg, profile)
    assert cfg.translators == ["primary-ollama"]

    cfg.providers[0].options["system_prompt"] = "two"
    key2 = TranslationPipeline.chain_config_key(cfg, profile)
    assert key1 != key2

    cfg.providers[0].model = "m-two"
    key3 = TranslationPipeline.chain_config_key(cfg, profile)
    assert key2 != key3

    cfg.providers[0].keys = ["secret-one"]
    key4 = TranslationPipeline.chain_config_key(cfg, profile)
    assert key3 != key4

    cfg2 = AppConfig(providers=[
        ProviderConfig(
            name="different-name", type="ollama-generic",
            endpoint="http://one:11434", model="m-two",
            options={"num_predict": 123, "system_prompt": "two"},
            keys=["secret-one"],
        ),
    ])
    cfg2.use_trans_cache = False
    key5 = TranslationPipeline.chain_config_key(cfg2, profile)
    assert key5 != key4  # instance identity is part of the pipeline key

    cfg.providers[0].enabled = False
    key_disabled = TranslationPipeline.chain_config_key(cfg, profile)
    assert key_disabled != key4
    cfg.providers[0].enabled = True

    chain = build_chain_from_config(cfg, profile)
    try:
        assert len(chain.translators) == 1
        tr = chain.translators[0]
        assert tr.provider_instance_id == "primary-ollama"
        assert tr.host == "http://one:11434"
        assert tr.model == "m-two"
        assert tr.num_predict == 123
        assert tr.system_prompt == "two"
    finally:
        chain.close()


def test_pipeline_builds_legacy_flat_fields_when_only_flat_config_exists():
    legacy = types.SimpleNamespace(
        translators=["google"],
        ollama_host="http://127.0.0.1:11434",
        ollama_model="",
        ollama_num_predict=512,
        deepl_api_key="",
        openai_endpoint="",
        openai_api_key="",
        openai_model="",
        libre_host="",
        lingva_host="",
        llm_system_prompt="",
        use_trans_cache=False,
        request_interval=0.0,
    )
    chain = build_chain_from_config(legacy, None)
    assert [t.name for t in chain.translators] == ["google"]


def test_engine_stdio_status_preserves_providers_and_adds_secret_free_details(qapp):
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QObject, Signal

    from crescent.ui.engine_stdio import PROTOCOL_VERSION, EngineStdio

    class StubController(QObject):
        translationReady = Signal()
        errorRaised = Signal(str, str)
        stateChanged = Signal()

        def __init__(self, cfg=None, parent=None):
            super().__init__(parent)
            self.running = False
            self.busy = False
            self.stage = "idle"
            self.activeProfile = "default"
            self.regionValid = True
            self.regionText = ""
            self.historyModel = types.SimpleNamespace(count=0)
            self.profileEditor = types.SimpleNamespace(values={})
            self.settings = types.SimpleNamespace(values={})
            self.providers = types.SimpleNamespace(
                enabledNames=["work-llm", "google"])
            self.portalAvailable = False
            self.portalPinned = False
            self.portalSourceTitle = ""
            self.stats = types.SimpleNamespace(
                reads=0, dropped=0, errors=0, uptimeSeconds=0,
                readability=1.0, stageStats={})
            if cfg is not None:
                self.cfg = cfg

        def shutdown(self):
            pass

    cfg = AppConfig(providers=[
        ProviderConfig(name="work-llm", type="openai-compat",
                       endpoint="https://llm.example/v1", model="m",
                       keys=["wire-secret-key"]),
        ProviderConfig(name="google", type="google"),
        ProviderConfig(name="off", type="deepl", enabled=False,
                       keys=["other-wire-secret"]),
    ])
    cfg._provider_diagnostics = ["provider instance 'x': unknown field 'old'"]
    controller = StubController(cfg)
    eng = EngineStdio(controller, wire_io=False)
    eng._emit = lambda _msg: None
    try:
        snap = eng.handle_line(
            json.dumps({"v": PROTOCOL_VERSION, "type": "status", "id": "s1"}))[0]
        assert snap["providers"] == ["work-llm", "google"]
        details = {d["name"]: d for d in snap["provider_details"]}
        assert set(details) == {"work-llm", "google", "off"}
        assert details["work-llm"]["key_count"] == 1
        assert details["off"]["enabled"] is False
        assert snap["provider_warnings"]
        wire = json.dumps(snap)
        assert "wire-secret-key" not in wire
        assert "other-wire-secret" not in wire
        assert "png" not in wire

        # Old stub controllers without cfg still work with additive fields.
        old = StubController(None)
        eng_old = EngineStdio(old, wire_io=False)
        eng_old._emit = lambda _msg: None
        snap_old = eng_old.handle_line(
            json.dumps({"v": PROTOCOL_VERSION, "type": "status", "id": "s2"}))[0]
        assert snap_old["providers"] == ["work-llm", "google"]
        assert snap_old["provider_details"] == []
        assert snap_old["provider_warnings"] == []
    finally:
        eng.stop()


def test_diagnostics_redacts_provider_secrets_and_reports_fallbacks(
        monkeypatch, tmp_path, cfg_dir):
    from crescent.logging_setup import (
        _collect_secret_values,
        _safe_config_summary,
        export_diagnostics,
    )

    state = tmp_path / "state"
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    provider = ProviderConfig(
        name="main", type="openai-compat", endpoint="https://llm.example/v1",
        model="m", keys=["provider-secret-alpha", "provider-secret-beta"],
        options={"api_key": "provider-option-secret", "temperature": 0.1},
    )
    mystery = ProviderConfig(name="mystery", type="mystery",
                             keys=["mystery-secret-epsilon"])
    cfg = AppConfig(providers=[provider, mystery],
                    deepl_api_key="flat-secret-gamma")
    cfg.save()

    loaded = AppConfig.load()
    secrets = _collect_secret_values(loaded)
    for secret in ("provider-secret-alpha", "provider-secret-beta",
                   "provider-option-secret", "flat-secret-gamma"):
        assert secret in secrets

    summary = _safe_config_summary(loaded)
    blob = json.dumps(summary)
    for secret in ("provider-secret-alpha", "provider-secret-beta",
                   "provider-option-secret", "flat-secret-gamma",
                   "mystery-secret-epsilon"):
        assert secret not in blob
    assert summary["providers"][0]["name"] == "main"
    assert summary["providers"][0]["key_count"] == 2
    assert "api_key" not in summary["providers"][0].get("options", {})
    assert any("unknown provider type" in w
               for w in summary.get("provider_diagnostics", []))
    assert "provider-secret-alpha" not in repr(provider)

    zip_path = export_diagnostics(
        zip_path=tmp_path / "diag.zip",
        log_content="provider-secret-alpha flat-secret-gamma\n",
        env_json={"nested": {"api_key": "env-secret-delta"}},
    )
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        all_text = "\n".join(
            zf.read(name).decode("utf-8", errors="replace")
            for name in zf.namelist())
        diagnostics = zf.read("diagnostics.txt").decode("utf-8")
        config_json = json.loads(zf.read("config.json").decode("utf-8"))
    for secret in ("provider-secret-alpha", "provider-secret-beta",
                   "provider-option-secret", "flat-secret-gamma",
                   "mystery-secret-epsilon", "env-secret-delta"):
        assert secret not in all_text
    assert "Provider migration/fallback warnings" in diagnostics
    assert "unknown provider type" in diagnostics
    assert config_json["providers"][0]["name"] == "main"


def test_worker_provider_check_uses_named_instance(monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from crescent.ui.worker import PipelineWorker

    cfg = AppConfig(providers=[
        ProviderConfig(
            name="custom-echo", type="deepl",
            keys=["instance-secret"],
        ),
    ])
    worker = PipelineWorker(wayland=False)
    worker.cfg = cfg
    statuses = []
    worker.providerStatus.connect(lambda *args: statuses.append(args))
    seen = []

    class FakeDeepL:
        def __init__(self, api_key="", **_kwargs):
            seen.append(api_key)

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult("Merhaba", "deepl")

    monkeypatch.setattr("crescent.translate.deepl.DeepLTranslator", FakeDeepL)
    # Custom non-legacy instance name goes through from_providers with keys.
    worker.checkProvider("custom-echo", "", "", "")
    assert seen == ["instance-secret"]
    assert statuses and statuses[-1][0] == "custom-echo"
    assert statuses[-1][1] is True


def test_secret_key_variants_encrypted_decrypted_and_redacted(cfg_dir, tmp_path):
    pytest.importorskip("cryptography")
    from crescent.logging_setup import (
        _collect_secret_values,
        _safe_config_summary,
        export_diagnostics,
    )

    assert _is_provider_secret_key("secret_key") is True
    assert _is_provider_secret_key("apiKeys") is True
    assert _is_provider_secret_key("accessToken") is True
    assert _is_provider_secret_key("myToken") is True
    assert _is_provider_secret_key("githubToken") is True
    assert _is_provider_secret_key("openaiApiKey") is True
    assert _is_provider_secret_key("Authorization") is True
    assert _is_provider_secret_key("clientSecret") is True
    assert _is_provider_secret_key("key_count") is False
    assert _is_provider_secret_key("max_tokens") is False
    assert _is_provider_secret_key("token_count") is False
    assert _is_provider_secret_key("num_predict") is False
    assert _is_provider_secret_key("temperature") is False
    assert _is_provider_secret_key("") is False
    assert _is_provider_secret_key(None) is False

    provider = ProviderConfig(
        name="main", type="openai-compat",
        endpoint="https://llm.example/v1", model="m",
        keys=["top-level-secret-key"],
        options={
            "secret_key": "secret-variant-alpha",
            "apiKeys": ["secret-variant-beta"],
            "accessToken": "secret-variant-gamma",
            "openaiApiKey": {"value": "secret-variant-delta"},
            "myToken": "secret-variant-epsilon",
            "githubToken": "secret-variant-zeta",
            "key_count": 3,
            "max_tokens": 99,
            "token_count": 4,
            "num_predict": 64,
            "temperature": 0.2,
            "note": "duplicated secret-variant-alpha value",
        },
    )
    cfg = AppConfig(providers=[provider])
    cfg.save()
    raw_text = (cfg_dir / "config.json").read_text(encoding="utf-8")
    raw = json.loads(raw_text)
    raw_opts = raw["providers"][0]["options"]
    assert raw_opts["secret_key"].startswith("enc:v1:")
    assert raw_opts["apiKeys"][0].startswith("enc:v1:")
    assert raw_opts["accessToken"].startswith("enc:v1:")
    assert raw_opts["openaiApiKey"]["value"].startswith("enc:v1:")
    assert raw_opts["myToken"].startswith("enc:v1:")
    assert raw_opts["githubToken"].startswith("enc:v1:")
    assert raw_opts["key_count"] == 3
    assert raw_opts["max_tokens"] == 99
    assert raw_opts["token_count"] == 4
    assert raw_opts["num_predict"] == 64
    assert raw_opts["temperature"] == 0.2
    assert "secret-variant-alpha" not in raw_opts["secret_key"]
    assert "secret-variant-beta" not in raw_opts["apiKeys"][0]
    assert "secret-variant-gamma" not in raw_opts["accessToken"]
    assert "secret-variant-delta" not in raw_opts["openaiApiKey"]["value"]
    for secret in ("secret-variant-beta", "secret-variant-gamma",
                   "secret-variant-delta", "secret-variant-epsilon",
                   "secret-variant-zeta"):
        assert secret not in raw_text

    loaded = AppConfig.load()
    opts = loaded.providers[0].options
    assert opts["secret_key"] == "secret-variant-alpha"
    assert opts["apiKeys"] == ["secret-variant-beta"]
    assert opts["accessToken"] == "secret-variant-gamma"
    assert opts["openaiApiKey"] == {"value": "secret-variant-delta"}
    assert opts["myToken"] == "secret-variant-epsilon"
    assert opts["githubToken"] == "secret-variant-zeta"
    assert loaded.providers[0].keys == ["top-level-secret-key"]

    all_secrets = (
        "top-level-secret-key", "secret-variant-alpha",
        "secret-variant-beta", "secret-variant-gamma",
        "secret-variant-delta", "secret-variant-epsilon",
        "secret-variant-zeta",
    )
    secrets = _collect_secret_values(loaded)
    for secret in all_secrets:
        assert secret in secrets

    summary = _safe_config_summary(loaded)
    blob = json.dumps(summary)
    for secret in all_secrets:
        assert secret not in blob
    assert summary["providers"][0]["options"]["key_count"] == 3
    assert summary["providers"][0]["options"]["max_tokens"] == 99
    assert summary["providers"][0]["options"]["token_count"] == 4
    assert summary["providers"][0]["options"]["num_predict"] == 64
    assert summary["providers"][0]["options"]["temperature"] == 0.2
    for key in ("secret_key", "apiKeys", "accessToken", "openaiApiKey",
                "myToken", "githubToken"):
        assert key not in summary["providers"][0]["options"]
    assert "secret-variant-alpha" not in summary["providers"][0]["options"]["note"]
    assert "secret-variant-alpha" not in repr(loaded.providers[0])

    zip_path = export_diagnostics(
        zip_path=tmp_path / "variants.zip",
        log_content=(
            "secret-variant-alpha secret-variant-delta "
            "secret-variant-epsilon secret-variant-zeta\n"),
    )
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        all_text = "\n".join(
            zf.read(name).decode("utf-8", errors="replace")
            for name in zf.namelist())
    for secret in all_secrets:
        assert secret not in all_text


def test_chain_config_key_never_contains_plaintext_credentials():
    profile = Profile(name="p")
    provider_cfg = AppConfig(providers=[
        ProviderConfig(
            name="deepl-main", type="deepl",
            keys=["provider-secret-one"],
            options={"secret_key": "provider-option-secret",
                     "note": "dup provider-secret-one"},
        ),
        ProviderConfig(
            name="llm-main", type="openai-compat",
            endpoint="https://llm.example/v1", model="m",
            keys=["provider-secret-two"],
        ),
    ])
    key1 = TranslationPipeline.chain_config_key(provider_cfg, profile)
    rendered1 = repr(key1)
    for secret in ("provider-secret-one", "provider-secret-two",
                   "provider-option-secret"):
        assert secret not in rendered1
        assert secret not in repr(provider_cfg)

    provider_cfg.providers[0].keys = ["provider-secret-three"]
    key2 = TranslationPipeline.chain_config_key(provider_cfg, profile)
    assert key1 != key2
    assert "provider-secret-three" not in repr(key2)

    legacy = AppConfig(
        translators=["deepl", "openai-compat"],
        deepl_api_key="flat-deepl-secret-one",
        openai_api_key="flat-openai-secret-one",
        openai_model="m-legacy",
        openai_endpoint="https://legacy/v1",
    )
    legacy_key1 = TranslationPipeline.chain_config_key(legacy, profile)
    legacy_rendered = repr(legacy_key1)
    assert "flat-deepl-secret-one" not in legacy_rendered
    assert "flat-openai-secret-one" not in legacy_rendered
    legacy.deepl_api_key = "flat-deepl-secret-two"
    legacy_key2 = TranslationPipeline.chain_config_key(legacy, profile)
    assert legacy_key1 != legacy_key2
    assert "flat-deepl-secret-two" not in repr(legacy_key2)
    assert "flat-deepl-secret-one" not in repr(legacy_key2)


def test_settings_editor_save_twice_keeps_provider_edits(qapp, cfg_dir):
    from crescent.ui.editors import SettingsEditor

    cfg = AppConfig(providers=[
        ProviderConfig(
            name="work", type="openai-compat",
            endpoint="https://one.example/v1", model="m1",
            keys=["key-one"], extra={"legacy_note": "keep"},
        ),
    ])
    assert any("legacy_note" in w for w in cfg.provider_diagnostics)
    editor = SettingsEditor(cfg)
    draft = [p.to_dict() for p in cfg.providers]
    draft[0]["model"] = "m2"
    draft[0]["keys"] = ["key-two"]
    editor.setValue("providers", draft)
    editor.save()

    first = AppConfig.load()
    assert first.providers[0].model == "m2"
    assert first.providers[0].keys == ["key-two"]
    assert any("legacy_note" in w for w in editor._cfg.provider_diagnostics)
    assert editor.values["providers"][0]["model"] == "m2"
    assert editor.values["openai_model"] == "m2"

    editor.save()
    second = AppConfig.load()
    assert second.providers[0].model == "m2"
    assert second.providers[0].keys == ["key-two"]
    assert any("legacy_note" in w for w in editor._cfg.provider_diagnostics)
    assert editor.values["providers"][0]["model"] == "m2"
    assert editor.values["providers"][0]["keys"] == ["key-two"]
    assert editor.values["openai_model"] == "m2"
    assert editor._cfg._legacy_snapshot == config._flat_provider_snapshot(editor._cfg)


def test_legacy_openai_compat_model_suffixes_migrate_and_build():
    cfg = AppConfig.from_dict({
        "translators": ["openai-compat:gpt-x"],
        "openai_endpoint": "https://x.example/v1",
        "openai_api_key": "k-x",
        "openai_model": "base-model",
    })
    assert cfg.translators == ["openai-compat:gpt-x"]
    assert len(cfg.providers) == 1
    p = cfg.providers[0]
    assert p.name == "openai-compat:gpt-x"
    assert p.type == "openai-compat"
    assert p.model == "gpt-x"
    assert p.endpoint == "https://x.example/v1"
    assert p.keys == ["k-x"]

    chain = TranslatorChain.from_providers(cfg.providers, use_cache=False)
    tr = chain.translators[0]
    assert tr.name == "openai-compat"
    assert tr.model == "gpt-x"
    assert tr.endpoint == "https://x.example/v1"
    assert tr.keys == ["k-x"]

    legacy_chain = TranslatorChain.from_names(
        ["openai-compat:gpt-y"], openai_endpoint="https://y.example/v1",
        openai_key="k-y", openai_model="ignored-base", use_cache=False)
    legacy_tr = legacy_chain.translators[0]
    assert legacy_tr.name == "openai-compat"
    assert legacy_tr.model == "gpt-y"
    assert legacy_tr.endpoint == "https://y.example/v1"
    assert legacy_tr.keys == ["k-y"]

    direct = AppConfig(providers=[
        {"name": "direct", "type": "openai-compat:gpt-z"},
    ])
    assert direct.providers[0].type == "openai-compat"
    assert direct.providers[0].model == "gpt-z"


def test_malformed_extra_options_preserved_and_diagnostics_survive_reload(cfg_dir):
    _write_config(cfg_dir, {
        "config_version": 2,
        "translators": ["google"],
        "providers": [{
            "name": "x",
            "type": "google",
            "extra": "raw-extra-value",
            "options": "not-an-object",
            "future": "kept",
        }],
    })
    cfg = AppConfig.load()
    p = cfg.providers[0]
    assert p.extra["legacy_extra"] == "raw-extra-value"
    assert p.extra["legacy_options"] == "not-an-object"
    assert p.extra["future"] == "kept"
    assert p.options == {}
    diag = "\n".join(cfg.provider_diagnostics)
    assert "legacy_extra" in diag
    assert "legacy_options" in diag
    assert "future" in diag

    cfg.save()
    again = AppConfig.load()
    assert again.providers[0].extra == p.extra
    diag2 = "\n".join(again.provider_diagnostics)
    assert "legacy_extra" in diag2
    assert "legacy_options" in diag2
    assert "future" in diag2


def test_providers_null_and_malformed_entries_fall_back_to_legacy(cfg_dir):
    for raw_providers in (None, [None]):
        _write_config(cfg_dir, {
            "config_version": 2,
            "translators": ["deepl"],
            "deepl_api_key": "legacy-deepl-key",
            "providers": raw_providers,
        })
        cfg = AppConfig.load()
        assert cfg.translators == ["deepl"]
        assert [p.type for p in cfg.providers] == ["deepl"]
        assert cfg.providers[0].keys == ["legacy-deepl-key"]
        diag = "\n".join(cfg.provider_diagnostics)
        assert "providers" in diag and "falling back" in diag

        from_dict_cfg = AppConfig.from_dict({
            "translators": ["deepl"],
            "deepl_api_key": "legacy-deepl-key",
            "providers": raw_providers,
        })
        assert [p.type for p in from_dict_cfg.providers] == ["deepl"]
        assert from_dict_cfg.providers[0].keys == ["legacy-deepl-key"]
        assert any("falling back" in w
                   for w in from_dict_cfg.provider_diagnostics)


def test_worker_provider_checks_use_instance_type_over_name_prefix(monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from crescent.ui.worker import PipelineWorker

    cfg = AppConfig(providers=[
        ProviderConfig(
            name="ollama-router", type="openai-compat",
            endpoint="https://router.example/v1", model="router-model",
            keys=["rk1", "rk2"],
        ),
        ProviderConfig(
            name="ollama-local", type="ollama-generic",
            endpoint="http://local.example:11434", model="local-model",
            options={"num_predict": 64},
        ),
    ])
    worker = PipelineWorker(wayland=False)
    worker.cfg = cfg
    statuses = []
    worker.providerStatus.connect(lambda *args: statuses.append(args))
    calls = []

    class FakeOpenAI:
        def __init__(self, **kwargs):
            calls.append(("openai", kwargs))

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult("router-ok", "openai-compat")

    class FakeOllama:
        def __init__(self, **kwargs):
            calls.append(("ollama", kwargs))

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult("local-ok", "ollama-generic")

    monkeypatch.setattr(
        "crescent.translate.openai_compat.OpenAICompatTranslator", FakeOpenAI)
    monkeypatch.setattr(
        "crescent.translate.ollama.OllamaGenericTranslator", FakeOllama)

    worker.checkProvider("ollama-router", "", "", "")
    kind, kwargs = calls[-1]
    assert kind == "openai"
    assert kwargs["endpoint"] == "https://router.example/v1"
    assert kwargs["model"] == "router-model"
    assert kwargs["keys"] == ["rk1", "rk2"]

    worker.checkProvider("ollama-local", "", "", "")
    kind, kwargs = calls[-1]
    assert kind == "ollama"
    assert kwargs["host"] == "http://local.example:11434"
    assert kwargs["model"] == "local-model"

    # Draft provider edits delivered by the controller override saved cfg.
    worker.setProviderDraft([{
        "name": "ollama-router", "type": "openai-compat",
        "enabled": True,
        "endpoint": "https://draft.example/v1", "model": "draft-model",
        "keys": ["dk1", "dk2"], "options": {}, "extra": {},
    }])
    worker.checkProvider("ollama-router", "", "", "")
    kind, kwargs = calls[-1]
    assert kind == "openai"
    assert kwargs["endpoint"] == "https://draft.example/v1"
    assert kwargs["model"] == "draft-model"
    assert kwargs["keys"] == ["dk1", "dk2"]
    assert statuses and statuses[-1][1] is True


def test_controller_test_provider_uses_draft_instances_and_legacy_flat(
        qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        requested = []
        drafts = []
        ctrl.providerCheckRequested.disconnect()
        ctrl.providerCheckRequested.connect(lambda *a: requested.append(a))
        ctrl.providerDraftProviders.connect(lambda p: drafts.append(p))

        # Existing legacy flat test contract when no matching instance exists.
        ctrl.settings.setValue("deepl_api_key", "new-key")
        ctrl.settings.setValue("ollama_host", "http://draft.test:11434")
        ctrl.settings.setValue("ollama_model", "translategemma:4b")
        ctrl.testProvider("ollama")
        assert requested[-1] == (
            "ollama", "http://draft.test:11434", "translategemma:4b", "new-key")

        # Draft provider instances with legacy-looking names use draft fields.
        draft = [
            ProviderConfig(
                name="ollama-router", type="openai-compat",
                endpoint="https://router.example/v1", model="router-model",
                keys=["rk1", "rk2"],
            ).to_dict(),
            ProviderConfig(
                name="ollama-local", type="ollama-generic",
                endpoint="http://local.example:11434", model="local-model",
            ).to_dict(),
            ProviderConfig(
                name="llm-main", type="deepl", keys=["dk-main"],
            ).to_dict(),
        ]
        ctrl.settings.setValue("providers", draft)
        ctrl.testProvider("ollama-router")
        assert requested[-1] == (
            "ollama-router", "https://router.example/v1", "router-model", "rk1")
        assert drafts and drafts[-1][0]["name"] == "ollama-router"
        ctrl.testProvider("ollama-local")
        assert requested[-1] == (
            "ollama-local", "http://local.example:11434", "local-model", "")
        ctrl.testProvider("llm-main")
        assert requested[-1] == ("llm-main", "", "", "dk-main")

        # A legacy-named instance in draft uses its edited draft fields.
        ctrl.settings.setValue("providers", [{
            "name": "ollama", "type": "ollama-generic", "enabled": True,
            "endpoint": "http://draft-instance:11434",
            "model": "draft-instance-model", "keys": [], "options": {},
            "extra": {},
        }])
        ctrl.testProvider("ollama")
        assert requested[-1] == (
            "ollama", "http://draft-instance:11434",
            "draft-instance-model", "")
    finally:
        ctrl.shutdown()
