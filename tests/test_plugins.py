"""Task 3.4: opt-in translator plugins — discovery, isolation, UI/config wiring."""
from __future__ import annotations

import json
import textwrap
import types

import pytest

from crescent import config, plugins
from crescent.config import AppConfig, ProviderConfig
from crescent.plugins import (
    PluginProviderTranslator,
    PluginUnavailableTranslator,
)
from crescent.translate.base import TranslateError
from crescent.translate.cache import TranslationCache
from crescent.translate.chain import TranslatorChain


@pytest.fixture
def plugins_root(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "profiles_dir", lambda: tmp_path / "profiles")
    plugins.clear_cache()
    root = tmp_path / "plugins"
    yield root
    plugins.clear_cache()


def _write_plugin(root, plugin_id: str, source: str):
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{plugin_id}.py"
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


def _echo_plugin_source(marker_path=None):
    marker = ""
    if marker_path is not None:
        marker = (
            "from pathlib import Path\n"
            f"Path({str(marker_path)!r}).write_text('loaded', encoding='utf-8')\n"
        )
    return f'''\
"""Echo plugin used by plugin API tests."""
from __future__ import annotations

{marker}from crescent.translate.base import TranslateResult, Translator

PLUGIN_NAME = "Echo Example"
PLUGIN_DESCRIPTION = "Repeats text with an instance/option prefix"
PLUGIN_VERSION = "1.2"


class EchoTranslator(Translator):
    name = "plugin-echo"

    def __init__(self, instance=None, options=None, keys=None, endpoint="",
                 model="", api_key="", **_kwargs):
        self.instance_name = getattr(instance, "name", "")
        self.prefix = str((options or {{}}).get("prefix") or "")
        self.keys = list(keys or [])
        self.api_key = api_key
        self.endpoint = endpoint
        self.model = model

    def translate(self, text, src="Japanese", dst="English", context=None):
        label = f"[{{self.instance_name}}|{{self.prefix}}|{{self.model}}]"
        return TranslateResult(label + text, "plugin-echo")


class BadTranslator(Translator):
    name = "plugin-bad"

    def __init__(self, keys=None, api_key="", **_kwargs):
        self.secret = api_key or ((keys or [""])[0] if keys else "")

    def translate(self, text, src="Japanese", dst="English", context=None):
        raise RuntimeError(f"plugin boom api_key={{self.secret}}")


class BrokenResultTranslator(Translator):
    name = "plugin-broken"

    def translate(self, text, src="Japanese", dst="English", context=None):
        return None


def _init_failure(instance=None, **_kwargs):
    raise RuntimeError("factory init boom")


def register():
    return [
        {{
            "id": "echo",
            "name": "Echo",
            "description": "Echo source text",
            "translator": EchoTranslator,
        }},
        {{
            "id": "bad",
            "name": "Bad",
            "description": "Always fails",
            "translator": BadTranslator,
        }},
        {{
            "id": "broken",
            "name": "Broken",
            "description": "Returns an invalid result",
            "translator": BrokenResultTranslator,
        }},
        {{
            "id": "initfail",
            "name": "Init fail",
            "description": "Factory raises",
            "translator": _init_failure,
        }},
    ]
'''


def test_discovery_lists_without_executing_disabled_plugin(plugins_root, tmp_path):
    marker = tmp_path / "loaded.marker"
    _write_plugin(plugins_root, "echo", _echo_plugin_source(marker))

    entries = plugins.discover_plugins()
    assert [e["id"] for e in entries] == ["echo"]
    entry = entries[0]
    assert entry["name"] == "Echo Example"
    assert entry["description"] == "Repeats text with an instance/option prefix"
    assert entry["version"] == "1.2"
    assert entry["enabled"] is False
    assert entry["loaded"] is False
    assert entry["status"] == "disabled"
    assert entry["providers"] == []
    assert entry["translatorCount"] == 0
    assert entry["error"] == ""
    assert not marker.exists(), "disabled plugin must never be imported"

    snap = plugins.plugin_snapshot([])
    assert snap["plugins"][0]["status"] == "disabled"
    assert snap["diagnostics"] == []
    assert not marker.exists()

    # Explicit opt-in loads/validates and exposes provider entries.
    loaded_entries = plugins.list_plugins(["echo"])
    loaded = loaded_entries[0]
    assert marker.exists()
    assert loaded["status"] == "ready"
    assert loaded["loaded"] is True
    assert loaded["enabled"] is True
    assert loaded["translatorCount"] == 4
    provider_ids = [p["id"] for p in loaded["providers"]]
    assert provider_ids == ["echo", "bad", "broken", "initfail"]
    echo_provider = loaded["providers"][0]
    assert echo_provider["providerType"] == "plugin:echo:echo"
    assert echo_provider["name"] == "Echo"


def test_discover_ignores_non_modules_and_reports_missing_enabled(plugins_root):
    plugins_root.mkdir(parents=True)
    (plugins_root / "_hidden.py").write_text("this is not python !!!", encoding="utf-8")
    (plugins_root / "notes.txt").write_text("ignore", encoding="utf-8")
    entries = plugins.discover_plugins(["absent"])
    assert [e["id"] for e in entries] == ["absent"]
    assert entries[0]["status"] == "error"
    assert "not installed" in entries[0]["error"]
    assert "absent.py" in entries[0]["error"]


def test_invalid_plugins_are_isolated_and_redacted(plugins_root, tmp_path):
    marker = tmp_path / "no-reg-marker"
    _write_plugin(plugins_root, "syntax_bad", "def register(:\n    pass\n")
    _write_plugin(
        plugins_root, "no_register",
        f"from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('x')\nPLUGIN_NAME='No Reg'\n")
    _write_plugin(
        plugins_root, "import_bad",
        '''\
PLUGIN_NAME = "Import Boom"
raise RuntimeError("import boom sk-abcdefghijklmnop")
def register():
    return {}
''')
    _write_plugin(
        plugins_root, "register_bad",
        '''\
def register():
    raise ValueError("register boom token=topsecretregistertoken")
''')
    _write_plugin(
        plugins_root, "contract_bad",
        '''\
def register():
    return {"id": "bad:id", "translator": object()}
''')
    _write_plugin(
        plugins_root, "contract_no_translate",
        '''\
class NoTranslate:
    pass

def register():
    return {"id": "bad", "translator": NoTranslate}
''')

    entries = {e["id"]: e for e in plugins.discover_plugins([
        "syntax_bad", "no_register", "import_bad", "register_bad",
        "contract_bad", "contract_no_translate", "absent",
    ])}
    assert entries["syntax_bad"]["status"] == "error"
    assert "syntax error" in entries["syntax_bad"]["error"].lower()
    assert entries["no_register"]["status"] == "error"
    assert "register()" in entries["no_register"]["error"]
    assert not marker.exists(), "statically invalid plugin must not be imported"

    assert entries["import_bad"]["status"] == "error"
    assert "failed to import" in entries["import_bad"]["error"]
    assert "sk-abcdefghijklmnop" not in entries["import_bad"]["error"]
    assert "[REDACTED]" in entries["import_bad"]["error"]

    assert entries["register_bad"]["status"] == "error"
    assert "register() failed" in entries["register_bad"]["error"]
    assert "topsecretregistertoken" not in entries["register_bad"]["error"]

    assert entries["contract_bad"]["status"] == "error"
    assert "invalid" in entries["contract_bad"]["error"].lower()
    assert "id" in entries["contract_bad"]["error"]

    assert entries["contract_no_translate"]["status"] == "error"
    assert "translate" in entries["contract_no_translate"]["error"].lower()

    assert entries["absent"]["status"] == "error"
    diags = plugins.plugin_diagnostics(list(entries.values()))
    assert any("import_bad" in d for d in diags)
    assert all("topsecretregistertoken" not in d and "sk-abcdefghijklmnop" not in d
               for d in diags)


def test_appconfig_enabled_plugins_defaults_persist_and_never_autorun(
        plugins_root, tmp_path):
    marker = tmp_path / "cfg-load-marker"
    _write_plugin(plugins_root, "echo", _echo_plugin_source(marker))
    assert AppConfig().enabled_plugins == []

    cfg = AppConfig()
    cfg.save()
    raw = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert raw["enabled_plugins"] == []
    loaded = AppConfig.load()
    assert loaded.enabled_plugins == []
    assert not marker.exists()

    cfg2 = AppConfig(enabled_plugins=["echo", "echo", "", "other"])
    assert cfg2.enabled_plugins == ["echo", "other"]
    cfg2.save()
    loaded2 = AppConfig.load()
    assert loaded2.enabled_plugins == ["echo", "other"]
    assert not marker.exists(), "config load alone must not execute plugins"

    from_dict = AppConfig.from_dict({"enabled_plugins": "echo, other,echo"})
    assert from_dict.enabled_plugins == ["echo", "other"]

    # Plugin provider types are preserved without unknown-type migration noise.
    provider_cfg = AppConfig(providers=[
        ProviderConfig(name="echo-one", type="plugin:echo:echo"),
    ])
    assert provider_cfg.providers[0].type == "plugin:echo:echo"
    assert not any("unknown provider type" in w
                   for w in provider_cfg.provider_diagnostics)


def test_chain_plugin_success_cache_identity_and_disabled_isolation(
        plugins_root, tmp_path):
    marker = tmp_path / "chain-marker"
    _write_plugin(plugins_root, "echo", _echo_plugin_source(marker))

    # Disabled plugin provider: no import, actionable non-retryable error.
    disabled_chain = TranslatorChain.from_providers(
        [ProviderConfig(name="echo-one", type="plugin:echo:echo",
                        options={"prefix": "P:"})],
        enabled_plugins=[], use_cache=False)
    assert len(disabled_chain.translators) == 1
    assert isinstance(disabled_chain.translators[0], PluginUnavailableTranslator)
    assert not marker.exists()
    out = disabled_chain.translate("hello", "English", "Turkish")
    assert out.result is None
    assert any("disabled" in e for e in out.errors)
    with pytest.raises(TranslateError) as excinfo:
        disabled_chain.translators[0].translate("hello", "English", "Turkish")
    assert excinfo.value.retryable is False
    assert not marker.exists()

    # Enabled plugin provider builds and translates through the chain.
    cache = TranslationCache(None)
    try:
        first = TranslatorChain.from_providers([
            ProviderConfig(
                name="echo-one", type="plugin:echo:echo",
                endpoint="https://plugin.example/v1", model="m-one",
                keys=["plugin-secret-one"], options={"prefix": "P:"}),
        ], enabled_plugins=["echo"], cache=cache, use_cache=True)
        translator = first.translators[0]
        assert isinstance(translator, PluginProviderTranslator)
        assert marker.exists()
        assert translator.provider_instance_id == "echo-one"
        assert translator.provider_instance_type == "plugin:echo:echo"
        assert translator.plugin_id == "echo"
        assert translator.descriptor_id == "echo"
        assert translator._inner.instance_name == "echo-one"
        assert translator._inner.prefix == "P:"
        assert translator._inner.endpoint == "https://plugin.example/v1"
        assert translator._inner.model == "m-one"
        assert translator._inner.api_key == "plugin-secret-one"
        assert translator._inner.keys == ["plugin-secret-one"]

        result = first.translate("hello", "English", "Turkish")
        assert result.result is not None
        assert result.result.text == "[echo-one|P:|m-one]hello"
        assert result.errors == []

        second = TranslatorChain.from_providers([
            ProviderConfig(
                name="echo-two", type="plugin:echo:echo",
                endpoint="https://plugin.example/v1", model="m-one",
                keys=["plugin-secret-one"], options={"prefix": "P:"}),
        ], enabled_plugins=["echo"], cache=cache, use_cache=True)
        assert TranslatorChain._cache_provider(translator) != \
            TranslatorChain._cache_provider(second.translators[0])
        assert TranslatorChain._health_key(translator) != \
            TranslatorChain._health_key(second.translators[0])
        result2 = second.translate("hello", "English", "Turkish")
        assert result2.result is not None
        assert result2.result.text == "[echo-two|P:|m-one]hello"
        # Same instance/options hits cache and keeps the same identity.
        cached = first.translate("hello", "English", "Turkish")
        assert cached.result.text == "[echo-one|P:|m-one]hello"
        assert cached.attempts and cached.attempts[0].ok
    finally:
        cache.close()


def test_chain_plugin_failure_isolation_redaction_shorthand_and_unknown(
        plugins_root):
    _write_plugin(plugins_root, "echo", _echo_plugin_source())
    cache = TranslationCache(None)
    try:
        # Failing plugin is isolated; the next provider succeeds.
        chain = TranslatorChain.from_providers([
            ProviderConfig(
                name="bad-one", type="plugin:echo:bad",
                keys=["top-secret-plugin-key"]),
            ProviderConfig(
                name="echo-two", type="plugin:echo:echo",
                options={"prefix": "OK:"}),
        ], enabled_plugins=["echo"], cache=cache, use_cache=True)
        out = chain.translate("hello", "English", "Turkish", context=[])
        assert out.result is not None
        assert out.result.text == "[echo-two|OK:|]hello"
        assert any("bad-one" in e for e in out.errors)
        joined = "\n".join(out.errors)
        assert "top-secret-plugin-key" not in joined
        assert "api_key=" not in joined or "[REDACTED]" in joined
        assert "plugin 'echo' translator 'bad'" in joined

        # Invalid plugin result is rejected without crashing.
        broken = TranslatorChain.from_providers([
            ProviderConfig(name="broken-one", type="plugin:echo:broken"),
        ], enabled_plugins=["echo"], use_cache=False)
        broken_out = broken.translate("hello", "English", "Turkish")
        assert broken_out.result is None
        assert any("invalid result" in e for e in broken_out.errors)

        # Factory init failure becomes a non-retryable placeholder error.
        initfail = TranslatorChain.from_providers([
            ProviderConfig(name="init-one", type="plugin:echo:initfail"),
        ], enabled_plugins=["echo"], use_cache=False)
        assert isinstance(initfail.translators[0], PluginUnavailableTranslator)
        init_out = initfail.translate("hello", "English", "Turkish")
        assert init_out.result is None
        assert any("failed to initialize" in e for e in init_out.errors)
        with pytest.raises(TranslateError) as excinfo:
            initfail.translators[0].translate("hello", "English", "Turkish")
        assert excinfo.value.retryable is False

        # Shorthand accepted when a plugin registers a single translator.
        _write_plugin(
            plugins_root, "single",
            '''\
from crescent.translate.base import TranslateResult, Translator
class Single(Translator):
    def translate(self, text, src="Japanese", dst="English", context=None):
        return TranslateResult("single:" + text, "single")
def register():
    return {"id": "solo", "translator": Single}
''')
        single = TranslatorChain.from_providers([
            ProviderConfig(name="s", type="plugin:single"),
        ], enabled_plugins=["single"], use_cache=False)
        assert single.translate("hi", "English", "Turkish").result.text == "single:hi"

        # A plugin whose descriptor id equals the plugin id can use shorthand;
        # a genuinely multi-translator plugin requires the full id.
        _write_plugin(
            plugins_root, "multi",
            '''\
from crescent.translate.base import TranslateResult, Translator
class A(Translator):
    def translate(self, text, src="Japanese", dst="English", context=None):
        return TranslateResult("A:" + text, "a")
class B(Translator):
    def translate(self, text, src="Japanese", dst="English", context=None):
        return TranslateResult("B:" + text, "b")
def register():
    return [
        {"id": "a", "translator": A},
        {"id": "b", "translator": B},
    ]
''')
        explicit = TranslatorChain.from_providers([
            ProviderConfig(name="m", type="plugin:multi:b"),
        ], enabled_plugins=["multi"], use_cache=False)
        assert explicit.translate("hi", "English", "Turkish").result.text == "B:hi"
        multi = TranslatorChain.from_providers([
            ProviderConfig(name="m", type="plugin:multi"),
        ], enabled_plugins=["multi"], use_cache=False)
        multi_out = multi.translate("hi", "English", "Turkish")
        assert multi_out.result is None
        assert any("multiple translators" in e for e in multi_out.errors)
        bad_id = TranslatorChain.from_providers([
            ProviderConfig(name="m2", type="plugin:echo:nope"),
        ], enabled_plugins=["echo"], use_cache=False)
        bad_out = bad_id.translate("hi", "English", "Turkish")
        assert any("has no translator 'nope'" in e for e in bad_out.errors)

        # Unknown/malformed plugin providers never execute and report clearly.
        unknown = TranslatorChain.from_providers([
            ProviderConfig(name="u", type="plugin:missing:echo"),
        ], enabled_plugins=["missing"], use_cache=False)
        assert isinstance(unknown.translators[0], PluginUnavailableTranslator)
        assert any("not installed" in e for e in
                   unknown.translate("hi", "English", "Turkish").errors)
        malformed = TranslatorChain.from_providers([
            ProviderConfig(name="mal", type="plugin:"),
        ], enabled_plugins=[], use_cache=False)
        assert any("invalid plugin provider type" in e for e in
                   malformed.translate("hi", "English", "Turkish").errors)
    finally:
        cache.close()


def test_worker_plugin_listing_and_provider_check(plugins_root, tmp_path,
                                                   monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from crescent.ui.worker import PipelineWorker

    marker = tmp_path / "worker-marker"
    _write_plugin(plugins_root, "echo", _echo_plugin_source(marker))
    worker = PipelineWorker(wayland=False)
    snapshots = []
    worker.pluginsListReady.connect(
        lambda request_id, snap: snapshots.append((request_id, snap)))

    worker.listPlugins(7, [])
    assert snapshots[-1][0] == 7
    assert snapshots[-1][1]["plugins"][0]["status"] == "disabled"
    assert snapshots[-1][1]["plugins"][0]["providers"] == []
    assert not marker.exists()

    worker.listPlugins(8, ["echo"])
    assert snapshots[-1][0] == 8
    ready = snapshots[-1][1]["plugins"][0]
    assert ready["status"] == "ready"
    assert ready["translatorCount"] == 4
    assert marker.exists()

    worker.cfg = AppConfig(
        enabled_plugins=["echo"],
        providers=[ProviderConfig(
            name="echo-one", type="plugin:echo:echo",
            options={"prefix": "W:"})],
    )
    statuses = []
    worker.providerStatus.connect(lambda *args: statuses.append(args))
    worker.checkProvider("echo-one", "", "", "")
    assert statuses and statuses[-1][0] == "echo-one"
    assert statuses[-1][1] is True
    assert "hello" in statuses[-1][2]

    # Draft plugin opt-in is honored for provider tests before Save.
    worker.cfg = AppConfig(enabled_plugins=[], providers=[ProviderConfig(
        name="echo-one", type="plugin:echo:echo", options={"prefix": "W:"})])
    worker.setPluginDraft(["echo"])
    worker.checkProvider("echo-one", "", "", "")
    assert statuses[-1][1] is True
    worker.setPluginDraft([])
    worker.checkProvider("echo-one", "", "", "")
    assert statuses[-1][1] is False
    assert "disabled" in statuses[-1][2]


def _wait_until(predicate, timeout_ms: int = 5000) -> bool:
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


def test_controller_plugin_draft_save_revert_diagnostics_and_worker(
        qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    import crescent.pipeline as pipeline_mod

    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))
    cfg_home = tmp_path / "cfg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg_home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    plugins_root = cfg_home / "crescent" / "plugins"
    marker = tmp_path / "controller-marker"
    _write_plugin(plugins_root, "echo", _echo_plugin_source(marker))

    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    toasts: list[str] = []
    ctrl.toastRequested.connect(toasts.append)
    try:
        assert ctrl.cfg.enabled_plugins == []
        assert ctrl.settings.values["enabled_plugins"] == []
        assert _wait_until(
            lambda: ctrl.plugins
            and ctrl.plugins[0]["id"] == "echo"
            and ctrl.plugins[0]["status"] == "disabled")
        assert not marker.exists(), "default startup must not load plugins"
        assert ctrl.plugins[0]["providers"] == []

        # Explicit draft enable validates on the worker and exposes providers.
        ctrl.setPluginEnabled("echo", True)
        assert ctrl.settings.dirty
        assert ctrl.enabledPlugins == ["echo"]
        assert ctrl.settings.values["enabled_plugins"] == ["echo"]
        assert _wait_until(
            lambda: ctrl.plugins
            and ctrl.plugins[0]["status"] == "ready"
            and ctrl.plugins[0]["loaded"]
            and ctrl.plugins[0]["translatorCount"] == 4)
        assert marker.exists()
        assert next(
            p["providerType"] for p in ctrl.plugins[0]["providers"]
        ) == "plugin:echo:echo"

        # Add a plugin provider, disable Google so the plugin is the chain,
        # and save: settings draft persistence applies enabled_plugins.
        assert ctrl.addProviderInstance("plugin:echo:echo", "echo-one") == "echo-one"
        echo_idx = ctrl.providerNames.index("echo-one")
        assert ctrl.setProviderKeys(echo_idx, ["controller-plugin-secret"])
        google_idx = ctrl.providerNames.index("google")
        ctrl.setProviderEnabled(google_idx, False)
        ctrl.saveSettings()
        assert not ctrl.settings.dirty
        assert ctrl.cfg.enabled_plugins == ["echo"]
        saved = AppConfig.load()
        assert saved.enabled_plugins == ["echo"]
        by_name = {p.name: p for p in saved.providers}
        assert by_name["echo-one"].type == "plugin:echo:echo"
        assert by_name["echo-one"].keys == ["controller-plugin-secret"]
        assert [entry["name"] for entry in ctrl.activeChain] == ["echo-one"]
        assert "controller-plugin-secret" not in json.dumps(ctrl.activeChain)

        # Capability + diagnostics report plugin status without secrets.
        caps = {cap["name"]: cap for cap in ctrl.capabilities}
        assert "Translator plugins" in caps
        assert caps["Translator plugins"]["ok"] is True
        assert "1 loaded" in caps["Translator plugins"]["detail"]
        diag = ctrl.diagnosticsReport
        assert "Translator plugins:" in diag
        assert "enabled=echo" in diag
        assert "echo-one" in diag
        assert "controller-plugin-secret" not in diag

        # Testing the draft plugin provider runs with draft plugin opt-in and
        # redacts credentials from errors.
        draft_plugins: list[object] = []
        ctrl.pluginDraftEnabled.disconnect()
        ctrl.pluginDraftEnabled.connect(draft_plugins.append)
        ctrl.testProvider("echo-one")
        assert draft_plugins and draft_plugins[-1] == ["echo"]
        assert _wait_until(
            lambda: ctrl.providerTestResults.get("echo-one", {}).get("status")
            == "ok")

        assert ctrl.addProviderInstance("plugin:echo:bad", "leaky") == "leaky"
        leaky_idx = ctrl.providerNames.index("leaky")
        ctrl.setProviderKeys(leaky_idx, ["controller-leak-secret"])
        ctrl.testProvider("leaky")
        assert _wait_until(
            lambda: ctrl.providerTestResults.get("leaky", {}).get("status")
            == "down")
        detail = ctrl.providerTestResults["leaky"]["detail"]
        assert "controller-leak-secret" not in detail
        assert "controller-leak-secret" not in ctrl.diagnosticsReport
        assert all("controller-leak-secret" not in t for t in toasts)

        # Disabling in the draft and reverting restores the saved opt-in.
        ctrl.setPluginEnabled("echo", False)
        assert ctrl.enabledPlugins == []
        assert ctrl.settings.dirty
        assert _wait_until(
            lambda: ctrl.plugins and ctrl.plugins[0]["status"] == "disabled"
            and ctrl.plugins[0]["providers"] == [])
        ctrl.revertSettings()
        assert not ctrl.settings.dirty
        assert ctrl.enabledPlugins == ["echo"]
        assert _wait_until(
            lambda: ctrl.plugins and ctrl.plugins[0]["status"] == "ready")

        # Persisted disable clears enabled_plugins on save.
        ctrl.setPluginEnabled("echo", False)
        ctrl.saveSettings()
        assert AppConfig.load().enabled_plugins == []
        assert _wait_until(
            lambda: ctrl.plugins and ctrl.plugins[0]["status"] == "disabled")

        # Stale/out-of-order worker replies after shutdown are dropped.
        before = ctrl.plugins
        ctrl.shutdown()
        ctrl._on_plugins_list(ctrl._plugins_request_id, {
            "plugins": [{
                "id": "late", "name": "Late", "enabled": True,
                "status": "ready", "loaded": True, "providers": [],
                "translatorCount": 0,
            }],
            "diagnostics": [],
            "directory": str(plugins_root),
        })
        assert ctrl.plugins == before
    finally:
        ctrl.shutdown()


def test_engine_stdio_status_protocol_and_pixel_rules_ignore_plugin_payloads(
        qapp, plugins_root, tmp_path):
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QObject, Signal

    from crescent.ui.engine_stdio import (
        _FORBIDDEN_KEYS,
        PROTOCOL_VERSION,
        EngineStdio,
        _find_forbidden,
    )

    marker = tmp_path / "engine-marker"
    _write_plugin(plugins_root, "echo", _echo_plugin_source(marker))
    assert set(_FORBIDDEN_KEYS) == {
        "png", "frame", "image", "pixels", "bitmap", "bg_patch_b64"}
    assert _find_forbidden({"plugin": {"png": "AAAA"}})
    assert not _find_forbidden({"plugin": "plugin:echo:echo"})

    class StubController(QObject):
        translationReady = Signal()
        errorRaised = Signal(str, str)
        stateChanged = Signal()

        def __init__(self, cfg, parent=None):
            super().__init__(parent)
            self.cfg = cfg
            self.running = False
            self.busy = False
            self.stage = "idle"
            self.activeProfile = "default"
            self.regionValid = True
            self.regionText = ""
            self.historyModel = types.SimpleNamespace(count=0)
            self.profileEditor = types.SimpleNamespace(values={})
            self.settings = types.SimpleNamespace(values={})
            self.providers = types.SimpleNamespace(enabledNames=["echo-one"])
            self.portalAvailable = False
            self.portalPinned = False
            self.portalSourceTitle = ""
            self.stats = types.SimpleNamespace(
                reads=0, dropped=0, errors=0, uptimeSeconds=0,
                readability=1.0, stageStats={})

        def shutdown(self):
            pass

    cfg = AppConfig(
        enabled_plugins=[],
        providers=[ProviderConfig(
            name="echo-one", type="plugin:echo:echo",
            keys=["wire-plugin-secret"])],
    )
    controller = StubController(cfg)
    eng = EngineStdio(controller, wire_io=False)
    eng._emit = lambda _msg: None
    try:
        snap = eng.handle_line(json.dumps({
            "v": PROTOCOL_VERSION, "type": "status", "id": "s1"}))[0]
        assert snap["type"] == "snapshot"
        assert snap["version"]
        assert snap["providers"] == ["echo-one"]
        detail = snap["provider_details"][0]
        assert detail["name"] == "echo-one"
        assert detail["type"] == "plugin:echo:echo"
        assert detail["key_count"] == 1
        wire = json.dumps(snap)
        assert "wire-plugin-secret" not in wire
        assert "png" not in wire
        assert not marker.exists()

        rejected = eng.handle_line(json.dumps({
            "v": PROTOCOL_VERSION, "type": "status", "id": "px",
            "png": "AAAA"}))[0]
        assert rejected["type"] == "error"
        assert "pixel" in rejected["message"]
    finally:
        eng.stop()


def test_diagnostics_summary_lists_enabled_plugins_without_secrets(
        plugins_root):
    from crescent.logging_setup import _collect_secret_values, _safe_config_summary

    cfg = AppConfig(
        enabled_plugins=["echo"],
        providers=[ProviderConfig(
            name="echo-one", type="plugin:echo:echo",
            keys=["diagnostics-plugin-secret"],
            options={"api_key": "diagnostics-option-secret"})],
    )
    cfg.save()
    loaded = AppConfig.load()
    secrets = _collect_secret_values(loaded)
    assert "diagnostics-plugin-secret" in secrets
    summary = _safe_config_summary(loaded)
    assert summary["enabled_plugins"] == ["echo"]
    blob = json.dumps(summary)
    assert "diagnostics-plugin-secret" not in blob
    assert "diagnostics-option-secret" not in blob
    assert summary["providers"][0]["type"] == "plugin:echo:echo"
    assert summary["providers"][0]["key_count"] == 1
