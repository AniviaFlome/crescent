"""Task 3.3: optional Argos Translate offline provider and model manager."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from crescent.config import AppConfig, ProviderConfig
from crescent.translate.base import TranslateError
from crescent.translate.chain import TranslatorChain
from crescent.ui.models import ProviderModel

ROOT = Path(__file__).resolve().parents[1]


class FakePkg:
    def __init__(self, from_code, to_code, *, from_name="", to_name="",
                 download_path=None, fail_download=None):
        self.from_code = from_code
        self.to_code = to_code
        self.from_name = from_name
        self.to_name = to_name
        self.download_path = download_path or f"/tmp/{from_code}-{to_code}.argosmodel"
        self.fail_download = fail_download
        self.downloads = 0

    def download(self):
        self.downloads += 1
        if self.fail_download:
            raise self.fail_download
        return self.download_path


class FakePackageModule:
    def __init__(self, installed=None, available=None, *,
                 fail_index=None, fail_install=None):
        self.installed = list(installed or [])
        self.available = list(available or [])
        self.fail_index = fail_index
        self.fail_install = fail_install
        self.index_updates = 0
        self.installed_paths = []
        self.uninstalled = []

    def update_package_index(self):
        self.index_updates += 1
        if self.fail_index:
            raise self.fail_index

    def get_installed_packages(self):
        return list(self.installed)

    def get_available_packages(self):
        return list(self.available)

    def install_from_path(self, path):
        if self.fail_install:
            raise self.fail_install
        self.installed_paths.append(path)

    def uninstall(self, pkg):
        self.uninstalled.append(pkg)
        self.installed = [p for p in self.installed if p is not pkg]


class FakeTranslateModule:
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail

    def translate(self, text, src, dst):
        self.calls.append((text, src, dst))
        if self.fail:
            raise self.fail
        return f"[{src}->{dst}] {text}"


def fake_backend(installed=None, available=None, *, fail_index=None,
                 fail_install=None, translate_fail=None):
    return SimpleNamespace(
        package=FakePackageModule(
            installed=installed, available=available,
            fail_index=fail_index, fail_install=fail_install),
        translate=FakeTranslateModule(fail=translate_fail),
    )


def _wait_until(predicate, timeout=4.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def _wait_qt(predicate, timeout_ms=4000):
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


# ---------------------------------------------------------------------------
# Lazy import / missing dependency degradation
# ---------------------------------------------------------------------------

def test_argos_module_import_is_lazy():
    code = (
        "import sys\n"
        "import crescent.translate.argos as argos\n"
        "assert 'argostranslate' not in sys.modules\n"
        "assert argos.available.__module__ == 'crescent.translate.argos'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], check=False, capture_output=True,
        text=True, timeout=30, env={**os.environ})
    assert proc.returncode == 0, proc.stderr


def test_missing_argos_dependency_degrades_with_actionable_errors(monkeypatch):
    from crescent.translate import argos

    monkeypatch.setattr(argos, "_load_backend", lambda: (_ for _ in ()).throw(
        argos.ArgosUnavailableError(argos.MISSING_DEPENDENCY_MESSAGE)))
    assert argos.available() is False
    info = argos.diagnostics()
    assert info["available"] is False and info["installed"] is False
    assert "Argos Translate is not installed" in info["error"]
    assert "pip install" not in info["error"].lower()

    snapshot = argos.manager_snapshot()
    assert snapshot["available"] is False
    assert snapshot["status"] == "missing"
    assert snapshot["installed_pairs"] == []
    assert "Argos Translate is not installed" in snapshot["error"]

    translator = argos.ArgosTranslator()
    with pytest.raises(TranslateError) as excinfo:
        translator.translate("hello", "English", "Japanese")
    assert excinfo.value.retryable is False
    assert "Argos Translate is not installed" in str(excinfo.value)

    chain = TranslatorChain.from_providers(
        [ProviderConfig(name="offline", type="argos")], use_cache=False)
    out = chain.translate("hello", "English", "Japanese")
    assert out.result is None
    assert any("Argos Translate is not installed" in e for e in out.errors)
    # Non-retryable failures must not trip the circuit breaker.
    assert out.attempts and out.attempts[0].ok is False
    assert chain.health_snapshot()["offline"]["failures"] == 0


def test_module_present_probe_does_not_import(monkeypatch):
    from crescent.translate import argos

    monkeypatch.setattr(argos.importlib.util, "find_spec", lambda name: object())
    info = argos.diagnostics(import_check=False)
    assert info["available"] is True
    assert info["installed"] is True
    assert info["error"] == ""
    assert argos.available(import_check=False) is True


# ---------------------------------------------------------------------------
# Translation, language mapping, Auto, unsupported pair
# ---------------------------------------------------------------------------

def test_argos_translate_success_and_language_mapping():
    from crescent.translate.argos import ArgosTranslator, language_code

    assert language_code("Japanese") == "ja"
    assert language_code("Chinese (Simplified)") == "zh"
    assert language_code("en") == "en"
    assert language_code("Auto") is None
    assert language_code("Klingon") is None

    installed = [FakePkg("ja", "en", from_name="Japanese", to_name="English")]
    backend = fake_backend(installed=installed)
    translator = ArgosTranslator(backend=backend)
    result = translator.translate("こんにちは", "Japanese", "English")
    assert result.text == "[ja->en] こんにちは"
    assert result.provider == "argos:ja-en"
    assert backend.translate.calls == [("こんにちは", "ja", "en")]


def test_argos_translate_auto_resolves_configured_or_unique_installed_source():
    from crescent.translate.argos import ArgosTranslator

    installed = [FakePkg("ja", "en", from_name="Japanese", to_name="English")]
    backend = fake_backend(installed=installed)
    translator = ArgosTranslator(backend=backend)
    result = translator.translate("こんにちは", "Auto", "English")
    assert result.text == "[ja->en] こんにちは"
    assert result.provider == "argos:ja-en"

    # Explicit default source wins over inference.
    installed = [
        FakePkg("ja", "en", from_name="Japanese", to_name="English"),
        FakePkg("fr", "en", from_name="French", to_name="English"),
    ]
    backend = fake_backend(installed=installed)
    translator = ArgosTranslator(source_lang="French", backend=backend)
    result = translator.translate("bonjour", "Auto", "English")
    assert result.provider == "argos:fr-en"
    assert backend.translate.calls == [("bonjour", "fr", "en")]

    # Ambiguous Auto without a configured default is a clean non-retryable error.
    translator = ArgosTranslator(backend=backend)
    with pytest.raises(TranslateError) as excinfo:
        translator.translate("bonjour", "Auto", "English")
    assert excinfo.value.retryable is False
    assert "multiple installed pairs match" in str(excinfo.value)

    # No installed pair matching the target is also clean and actionable.
    empty = ArgosTranslator(backend=fake_backend(installed=[]))
    with pytest.raises(TranslateError) as excinfo:
        empty.translate("こんにちは", "Auto", "English")
    assert excinfo.value.retryable is False
    assert "no installed language pair targets en" in str(excinfo.value)


def test_argos_translate_unsupported_missing_pair_and_backend_errors():
    from crescent.translate.argos import ArgosTranslator

    installed = [FakePkg("ja", "en", from_name="Japanese", to_name="English")]
    backend = fake_backend(installed=installed)
    translator = ArgosTranslator(backend=backend)
    with pytest.raises(TranslateError) as excinfo:
        translator.translate("hello", "English", "Klingon")
    assert excinfo.value.retryable is False
    assert "does not support target language" in str(excinfo.value)

    with pytest.raises(TranslateError) as excinfo:
        translator.translate("hello", "Klingon", "English")
    assert excinfo.value.retryable is False
    assert "does not support source language" in str(excinfo.value)

    with pytest.raises(TranslateError) as excinfo:
        translator.translate("hello", "English", "Japanese")
    assert excinfo.value.retryable is False
    assert "is not installed" in str(excinfo.value)
    assert "ja-en" in str(excinfo.value)

    failing = ArgosTranslator(backend=fake_backend(
        installed=installed, translate_fail=RuntimeError("model exploded")))
    with pytest.raises(TranslateError) as excinfo:
        failing.translate("こんにちは", "Japanese", "English")
    assert excinfo.value.retryable is False
    assert "model exploded" in str(excinfo.value)


# ---------------------------------------------------------------------------
# Model manager helpers
# ---------------------------------------------------------------------------

def test_argos_list_install_remove_helpers_with_fake_backend():
    from crescent.translate import argos

    installed = [
        FakePkg("ja", "en", from_name="Japanese", to_name="English"),
        FakePkg("en", "ja", from_name="English", to_name="Japanese"),
        FakePkg("ja", "en", from_name="Japanese", to_name="English"),
    ]
    available_pkg = FakePkg("en", "ja", download_path="/tmp/en-ja.argosmodel")
    backend = fake_backend(installed=installed, available=[available_pkg])

    packages = argos.list_installed_packages(backend)
    assert [p["pair"] for p in packages] == ["en-ja", "ja-en", "ja-en"]
    pairs = argos.list_installed_pairs(backend)
    assert [p["pair"] for p in pairs] == ["en-ja", "ja-en"]
    assert pairs[0]["label"] == "English → Japanese"

    progress_events = []
    info = argos.install_language_package(
        "English", "Japanese", backend=backend,
        progress=lambda fraction, message: progress_events.append(
            (fraction, message)))
    assert info["pair"] == "en-ja"
    assert backend.package.index_updates == 1
    assert available_pkg.downloads == 1
    assert backend.package.installed_paths == ["/tmp/en-ja.argosmodel"]
    assert progress_events[0][0] < progress_events[-1][0]
    assert progress_events[-1][0] == 1.0
    assert "Installed" in progress_events[-1][1]

    removed = argos.remove_language_package("en-ja", backend=backend)
    assert removed["pair"] == "en-ja"
    assert len(backend.package.uninstalled) == 1
    with pytest.raises(argos.ArgosError, match="not installed"):
        argos.remove_language_package("en", "ja", backend=backend)


def test_argos_install_errors_cancel_and_snapshot():
    from crescent.translate import argos

    offline = fake_backend(available=[FakePkg("en", "ja")])
    offline.package.fail_index = OSError("dns offline")
    with pytest.raises(argos.ArgosError) as excinfo:
        argos.install_language_package("en", "ja", backend=offline)
    assert "network" in str(excinfo.value).lower()

    missing_pair = fake_backend(available=[FakePkg("en", "fr")])
    with pytest.raises(argos.ArgosError, match="no downloadable package"):
        argos.install_language_package("en", "ja", backend=missing_pair)

    failed_install = fake_backend(
        available=[FakePkg("en", "ja")],
        fail_install=OSError("disk full"))
    with pytest.raises(argos.ArgosError, match="disk full"):
        argos.install_language_package("en", "ja", backend=failed_install)

    cancel = threading.Event()
    backend = fake_backend(available=[FakePkg("en", "ja")])

    def progress(fraction, message):
        if fraction >= 0.15:
            cancel.set()

    with pytest.raises(argos.ArgosCancelled):
        argos.install_language_package(
            "en", "ja", backend=backend, progress=progress, cancel=cancel)
    assert backend.package.installed_paths == []

    snapshot = argos.manager_snapshot(fake_backend(
        installed=[FakePkg("ja", "en", from_name="Japanese", to_name="English")]))
    assert snapshot["status"] == "ready"
    assert snapshot["installed_pairs"][0]["pair"] == "ja-en"


# ---------------------------------------------------------------------------
# Worker manager: request ids, progress, concurrent jobs, cancellation
# ---------------------------------------------------------------------------

def test_worker_argos_list_missing_dependency():
    pytest.importorskip("PySide6.QtCore")
    from crescent.ui.worker import PipelineWorker

    worker = PipelineWorker(wayland=False)
    results = []
    worker.argosListReady.connect(lambda rid, snap: results.append((rid, snap)))
    worker.listArgos(11)
    assert len(results) == 1
    rid, snapshot = results[0]
    assert rid == 11
    assert snapshot["status"] == "missing"
    assert snapshot["available"] is False
    assert "Argos Translate is not installed" in snapshot["error"]
    assert "pip install" not in snapshot["error"].lower()


def test_worker_argos_install_progress_concurrency_and_remove(
        qapp, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from crescent.translate import argos
    from crescent.ui.worker import PipelineWorker

    started = threading.Event()
    release = threading.Event()
    calls = []

    def fake_install(from_code, to_code, *, backend=None, progress=None, cancel=None):
        calls.append(("install", from_code, to_code))
        if progress:
            progress(0.4, "Downloading package")
        started.set()
        release.wait(3.0)
        if cancel is not None and cancel.is_set():
            raise argos.ArgosCancelled("Argos model operation cancelled")
        if progress:
            progress(1.0, "Installed package")
        return {"label": "English → Japanese", "pair": "en-ja"}

    def fake_remove(from_code, to_code, *, backend=None):
        calls.append(("remove", from_code, to_code))
        return {"label": "English → Japanese", "pair": "en-ja"}

    snapshot = {
        "available": True, "installed": True, "status": "ready", "error": "",
        "installed_pairs": [{"pair": "en-ja", "label": "English → Japanese"}],
        "installed_packages": [{"pair": "en-ja"}],
    }
    monkeypatch.setattr(argos, "install_language_package", fake_install)
    monkeypatch.setattr(argos, "remove_language_package", fake_remove)
    monkeypatch.setattr(argos, "manager_snapshot", lambda backend=None: dict(snapshot))

    worker = PipelineWorker(wayland=False)
    progress_events = []
    installs = []
    lists = []
    removes = []
    worker.argosProgress.connect(
        lambda rid, frac, msg: progress_events.append((rid, frac, msg)))
    worker.argosInstallReady.connect(
        lambda rid, ok, msg, snap: installs.append((rid, ok, msg, snap)))
    worker.argosListReady.connect(
        lambda rid, snap: lists.append((rid, snap)))
    worker.argosRemoveReady.connect(
        lambda rid, ok, msg, snap: removes.append((rid, ok, msg, snap)))

    worker.installArgos(5, "en", "ja")
    assert started.wait(2.0)
    assert _wait_qt(lambda: any(rid == 5 and frac == 0.4
                                for rid, frac, _ in progress_events))

    # A second job and a list request while busy are rejected, not queued.
    worker.installArgos(6, "ja", "en")
    assert _wait_qt(lambda: any(rid == 6 for rid, *_ in installs))
    assert installs[-1][1] is False
    assert "already running" in installs[-1][2].lower()
    worker.listArgos(7)
    assert lists[-1][0] == 7 and lists[-1][1].get("busy") is True
    assert "already running" in lists[-1][1]["error"].lower()

    release.set()
    assert _wait_qt(lambda: any(rid == 5 for rid, *_ in installs))
    ok_install = next(item for item in installs if item[0] == 5)
    assert ok_install[1] is True
    assert "Installed Argos English → Japanese" in ok_install[2]
    assert ok_install[3]["installed_pairs"][0]["pair"] == "en-ja"

    worker.removeArgos(8, "en", "ja")
    assert _wait_qt(lambda: any(rid == 8 for rid, *_ in removes))
    ok_remove = removes[-1]
    assert ok_remove[0] == 8 and ok_remove[1] is True
    assert "Removed Argos" in ok_remove[2]
    assert calls == [("install", "en", "ja"), ("remove", "en", "ja")]

    worker.listArgos(9)
    assert lists[-1][0] == 9 and lists[-1][1]["status"] == "ready"


def test_worker_argos_cancel_and_error_paths(qapp, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from crescent.translate import argos
    from crescent.ui.worker import PipelineWorker

    started = threading.Event()

    def blocking_install(from_code, to_code, *, backend=None, progress=None, cancel=None):
        started.set()
        assert cancel is not None
        assert cancel.wait(2.0)
        raise argos.ArgosCancelled("Argos model operation cancelled")

    monkeypatch.setattr(argos, "install_language_package", blocking_install)
    monkeypatch.setattr(argos, "manager_snapshot", lambda backend=None: {
        "available": True, "installed": True, "status": "ready", "error": "",
        "installed_pairs": [], "installed_packages": [],
    })
    worker = PipelineWorker(wayland=False)
    installs = []
    worker.argosInstallReady.connect(
        lambda rid, ok, msg, snap: installs.append((rid, ok, msg, snap)))
    worker.installArgos(21, "en", "ja")
    assert started.wait(2.0)
    worker.cancelArgos()
    assert _wait_qt(lambda: any(rid == 21 for rid, *_ in installs))
    rid, ok, msg, _snap = installs[-1]
    assert rid == 21 and ok is False
    assert "cancel" in msg.lower()

    def failing_install(from_code, to_code, *, backend=None, progress=None, cancel=None):
        raise OSError("network down")

    monkeypatch.setattr(argos, "install_language_package", failing_install)
    worker.installArgos(22, "en", "ja")
    assert _wait_qt(lambda: any(rid == 22 for rid, *_ in installs))
    rid, ok, msg, _snap = installs[-1]
    assert rid == 22 and ok is False
    assert "network down" in msg


# ---------------------------------------------------------------------------
# Config, chain, provider model
# ---------------------------------------------------------------------------

def test_argos_provider_config_chain_and_model_metadata():
    from crescent.translate.argos import ArgosTranslator

    cfg = AppConfig(providers=[ProviderConfig(
        name="offline-argos", type="argos", options={"source_lang": "Japanese"})])
    assert not any("unknown provider type" in w for w in cfg.provider_diagnostics)
    assert cfg.providers[0].type == "argos"
    assert cfg.translators == ["offline-argos"]

    chain = TranslatorChain.from_providers(cfg.providers, use_cache=False)
    assert len(chain.translators) == 1
    translator = chain.translators[0]
    assert isinstance(translator, ArgosTranslator)
    assert translator.name == "argos"
    assert translator.source_lang == "Japanese"
    assert translator.provider_instance_id == "offline-argos"

    model = ProviderModel([])
    assert model.addInstance(ProviderConfig(name="offline-argos", type="argos"))
    idx = model.index(0, 0)
    assert "Argos Translate" in model.data(idx, ProviderModel.DisplayRole)
    assert model.data(idx, ProviderModel.ProviderTypeRole) == "argos"
    assert model.setOption(0, "source_lang", "Japanese")
    assert model.instanceAt(0).options["source_lang"] == "Japanese"


def test_argos_chain_translate_uses_fake_backend(monkeypatch):
    from crescent.translate import argos

    backend = fake_backend(installed=[
        FakePkg("ja", "en", from_name="Japanese", to_name="English"),
        FakePkg("en", "ja", from_name="English", to_name="Japanese"),
    ])
    monkeypatch.setattr(argos, "_load_backend", lambda: backend)
    chain = TranslatorChain.from_providers([
        ProviderConfig(name="offline-argos", type="argos")], use_cache=False)
    out = chain.translate("こんにちは", "Japanese", "English")
    assert out.result is not None
    assert out.result.text == "[ja->en] こんにちは"
    assert out.result.provider == "argos:ja-en"
    assert chain.health_snapshot()["offline-argos"]["last_success"] > 0


# ---------------------------------------------------------------------------
# Controller integration: properties, slots, stale/shutdown guards
# ---------------------------------------------------------------------------

def _skip_ocr_model_download(monkeypatch) -> None:
    import crescent.pipeline as pipeline_mod

    monkeypatch.setattr(
        pipeline_mod, "prepare_rec_model",
        lambda *_args, **_kwargs: ("bundled", None, None))


def test_controller_argos_state_actions_stale_and_shutdown(
        qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    _skip_ocr_model_download(monkeypatch)
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        # Missing package state is surfaced immediately with actionable text.
        assert ctrl.argosAvailable is False
        assert ctrl.argosStatus == "missing"
        assert "Argos Translate is not installed" in ctrl.argosError
        assert "pip install" not in ctrl.argosError.lower()
        cap = next(c for c in ctrl.capabilities if c["name"] == "Argos Translate")
        assert cap["ok"] is False
        assert "pip install" not in cap["detail"].lower()
        assert "pip install" not in cap["hint"].lower()
        assert "Argos Translate:" in ctrl.diagnosticsReport

        # Adding an Argos provider instance through the controller works and
        # does not require argostranslate at draft/save time.
        assert ctrl.addProviderInstance("argos", "offline-argos") == "offline-argos"
        argos_idx = ctrl.providerNames.index("offline-argos")
        assert ctrl.setProviderOption(argos_idx, "source_lang", "Japanese")
        instance = ctrl._providers.instanceAt(argos_idx)
        assert instance.type == "argos"
        assert instance.options["source_lang"] == "Japanese"

        # Stale list and install/remove results are dropped.
        ctrl.argosListRequested.disconnect()
        ctrl._on_argos_list(ctrl._argos_list_id - 1, {
            "available": True, "status": "ready",
            "installed_pairs": [{"pair": "ja-en"}],
        })
        assert ctrl.argosAvailable is False
        assert ctrl.argosInstalledPairs == []

        install_requests = []
        ctrl.argosInstallRequested.disconnect()
        ctrl.argosInstallRequested.connect(
            lambda *args: install_requests.append(args))
        toasts = []
        ctrl.toastRequested.connect(toasts.append)
        changed = []
        ctrl.argosChanged.connect(lambda: changed.append(True))

        assert ctrl.installArgosPair("Japanese", "English") is True
        assert ctrl.argosBusy is True
        assert ctrl.argosOperation == "install"
        assert install_requests[-1][1:] == ("ja", "en")
        install_id = install_requests[-1][0]
        assert changed

        # Concurrent operations and invalid pairs are rejected visibly.
        assert ctrl.installArgosPair("English", "Japanese") is False
        assert any("already running" in t.lower() for t in toasts)
        assert ctrl.removeArgosPair("ja", "en") is False
        assert any("already running" in t.lower() for t in toasts)
        assert ctrl.installArgosPair("Klingon", "English") is False
        assert "unsupported" in ctrl.argosError.lower()

        # Progress with stale id is ignored; current progress updates state.
        ctrl._on_argos_progress(install_id - 1, 0.9, "stale")
        assert ctrl.argosProgress == 0.0
        ctrl._on_argos_progress(install_id, 0.5, "Downloading")
        assert ctrl.argosProgress == pytest.approx(0.5)
        assert ctrl.argosStage == "Downloading"

        snapshot = {
            "available": True, "installed": True, "status": "ready", "error": "",
            "installed_pairs": [{
                "from_code": "ja", "to_code": "en", "pair": "ja-en",
                "from_name": "Japanese", "to_name": "English",
                "label": "Japanese → English",
            }],
            "installed_packages": [{
                "from_code": "ja", "to_code": "en", "pair": "ja-en",
            }],
        }
        # Stale result id never clears busy or applies state.
        ctrl._on_argos_install_ready(install_id - 1, True, "stale", snapshot)
        assert ctrl.argosBusy is True
        assert ctrl.argosInstalledPairs == []

        ctrl._on_argos_install_ready(
            install_id, True, "Installed Argos Japanese → English", snapshot)
        assert ctrl.argosBusy is False
        assert ctrl.argosOperation == ""
        assert ctrl.argosAvailable is True
        assert ctrl.argosInstalledPairs[0]["pair"] == "ja-en"
        assert ctrl.argosError == ""
        assert "ja-en" in ctrl.diagnosticsReport

        # Error result surfaces in state and toast.
        ctrl.installArgosPair("en", "ja")
        failed_id = install_requests[-1][0]
        ctrl._on_argos_install_ready(
            failed_id, False, "download failed: offline",
            {"available": True, "installed": True, "status": "error",
             "error": "download failed: offline",
             "installed_pairs": snapshot["installed_pairs"],
             "installed_packages": snapshot["installed_packages"]})
        assert ctrl.argosBusy is False
        assert "download failed" in ctrl.argosError
        assert any("download failed" in t for t in toasts)

        # Remove request/result and pair parsing.
        remove_requests = []
        ctrl.argosRemoveRequested.disconnect()
        ctrl.argosRemoveRequested.connect(
            lambda *args: remove_requests.append(args))
        assert ctrl.removeArgosPair("ja-en") is True
        assert remove_requests[-1][1:] == ("ja", "en")
        remove_id = remove_requests[-1][0]
        ctrl._on_argos_remove_ready(
            remove_id, True, "Removed Argos Japanese → English",
            {"available": True, "installed": True, "status": "ready",
             "error": "", "installed_pairs": [], "installed_packages": []})
        assert ctrl.argosBusy is False
        assert ctrl.argosInstalledPairs == []

        # Cancel request is forwarded while a job is active.
        cancelled = []
        ctrl.argosCancelRequested.disconnect()
        ctrl.argosCancelRequested.connect(lambda: cancelled.append(True))
        assert ctrl.installArgosPair("en", "ja") is True
        busy_id = install_requests[-1][0]
        ctrl.cancelArgosOperation()
        assert cancelled
        assert ctrl.argosStage == "Cancelling…"

        # Shutdown clears busy state and drops late results/progress.
        toasts_before = len(toasts)
        snapshot_before = list(ctrl.argosInstalledPairs)
        ctrl.shutdown()
        assert ctrl.argosBusy is False
        ctrl._on_argos_progress(busy_id, 0.9, "late progress")
        ctrl._on_argos_install_ready(busy_id, True, "late install", snapshot)
        ctrl._on_argos_list(ctrl._argos_list_id, snapshot)
        assert ctrl.argosInstalledPairs == snapshot_before
        assert len(toasts) == toasts_before
    finally:
        ctrl.shutdown()


def test_controller_argos_missing_dependency_install_degrades_through_worker(
        qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    _skip_ocr_model_download(monkeypatch)
    from crescent.translate import argos
    monkeypatch.setattr(argos, "_load_backend", lambda: (_ for _ in ()).throw(
        argos.ArgosUnavailableError(argos.MISSING_DEPENDENCY_MESSAGE)))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    toasts = []
    ctrl.toastRequested.connect(toasts.append)
    try:
        # Controller validation accepts the action, worker reports the missing
        # dependency without crashing or hanging.
        assert ctrl.installArgosPair("English", "Japanese") is True
        assert ctrl.argosBusy is True
        assert _wait_qt(lambda: not ctrl.argosBusy)
        assert ctrl.argosAvailable is False
        assert ctrl.argosStatus == "missing"
        assert "Argos Translate is not installed" in ctrl.argosError
        assert any("Argos Translate is not installed" in t for t in toasts)

        ctrl.refreshArgosModels()
        assert _wait_qt(lambda: "Argos Translate is not installed"
                        in ctrl.argosError)
    finally:
        ctrl.shutdown()


# ---------------------------------------------------------------------------
# Packaging metadata and QML wiring presence
# ---------------------------------------------------------------------------

def test_argos_packaging_extras_nix_and_appimage_opt_in():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = pyproject["project"]["dependencies"]
    extras = pyproject["project"]["optional-dependencies"]
    assert not any("argostranslate" in dep for dep in deps)
    assert "argos" in extras
    assert any("argostranslate" in dep for dep in extras["argos"])

    package_nix = (ROOT / "nix" / "package.nix").read_text(encoding="utf-8")
    assert "withArgos ? false" in package_nix
    assert "py.argostranslate" in package_nix
    assert "lib.optionals withArgos" in package_nix

    flake = (ROOT / "flake.nix").read_text(encoding="utf-8")
    assert "with-argos = crescent.override { withArgos = true; };" in flake
    assert "withArgos = true;" in flake

    appimage = (ROOT / "scripts" / "build-appimage.sh").read_text(encoding="utf-8")
    assert "WITH_ARGOS" in appimage
    assert "argostranslate>=1.9" in appimage


def test_argos_qml_wiring_present():
    labels = (ROOT / "src/crescent/ui/qml/components/Labels.js").read_text(
        encoding="utf-8")
    assert '"argos": qsTr("Argos Translate")' in labels
    card = (ROOT / "src/crescent/ui/qml/components/ProviderInstanceCard.qml").read_text(
        encoding="utf-8")
    assert "isArgos" in card
    assert 'source_lang' in card
    settings = (ROOT / "src/crescent/ui/qml/settings/TranslationSettings.qml").read_text(
        encoding="utf-8")
    for marker in (
        '"argos"', "argosManagerCard", "argosRefreshButton",
        "argosInstallPairButton", "argosInstalledPairs", "argosErrorText",
        "installArgosPair", "removeArgosPair", "cancelArgosOperation",
    ):
        assert marker in settings
