"""GUI responsiveness, coalescing, lazy page loading, and render backend."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtTest import QTest

from crescent.ui.app import (
    RENDER_BACKEND_ENV,
    apply_render_environment,
    select_quick_backend,
)


def _wait_until(predicate, timeout_ms: int = 3000) -> bool:
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    waited = 0
    while waited < timeout_ms:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        QTest.qWait(10)
        waited += 10
    return bool(predicate())


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    yield ctrl
    ctrl.shutdown()
    qapp.processEvents()


# ---------------------------------------------------------------------------
# Render backend selection (GPU/RHI default, deterministic offscreen/CI)
# ---------------------------------------------------------------------------

def test_render_backend_defaults_to_gpu_rhi_when_available():
    env = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}
    assert select_quick_backend(env) is None


def test_render_backend_falls_back_to_software_offscreen_ci_headless():
    assert select_quick_backend({"QT_QPA_PLATFORM": "offscreen"}) == "software"
    assert select_quick_backend({"CI": "true", "DISPLAY": ":0"}) == "software"
    assert select_quick_backend({"DISPLAY": ":0"}, headless=True) == "software"
    assert select_quick_backend({}) == "software"
    assert select_quick_backend({"DISPLAY": ":0",
                                 "LIBGL_ALWAYS_SOFTWARE": "1"}) == "software"


def test_render_backend_explicit_override_and_existing_vars():
    # Explicit Crescent override wins over offscreen/CI heuristics.
    assert select_quick_backend({
        "QT_QPA_PLATFORM": "offscreen",
        "CI": "true",
        RENDER_BACKEND_ENV: "gpu",
    }) is None
    assert select_quick_backend({
        "DISPLAY": ":0",
        RENDER_BACKEND_ENV: "software",
    }) == "software"
    # Already-exported Qt variable is preserved verbatim.
    assert select_quick_backend({
        "DISPLAY": ":0",
        "QT_QUICK_BACKEND": "software",
    }) == "software"
    assert select_quick_backend({
        "QT_QPA_PLATFORM": "offscreen",
        "QT_QUICK_BACKEND": "rhi",
    }) == "rhi"


def test_apply_render_environment_sets_only_software_fallback():
    gpu_env = {"DISPLAY": ":0"}
    assert apply_render_environment(gpu_env) is None
    assert "QT_QUICK_BACKEND" not in gpu_env

    offscreen = {"QT_QPA_PLATFORM": "offscreen"}
    assert apply_render_environment(offscreen) == "software"
    assert offscreen["QT_QUICK_BACKEND"] == "software"

    forced = {"DISPLAY": ":0", RENDER_BACKEND_ENV: "rhi"}
    assert apply_render_environment(forced) is None
    assert "QT_QUICK_BACKEND" not in forced
    # Explicit GPU override also wins over an ambient software value.
    forced2 = {"DISPLAY": ":0", RENDER_BACKEND_ENV: "gpu",
               "QT_QUICK_BACKEND": "software"}
    assert apply_render_environment(forced2) is None
    assert "QT_QUICK_BACKEND" not in forced2


def test_packaging_does_not_force_software_quick_backend_globally():
    root = Path(__file__).resolve().parents[1]
    package_nix = (root / "nix" / "package.nix").read_text(encoding="utf-8")
    assert "--set-default QT_QUICK_BACKEND software" not in package_nix
    # CI/check envs still pin deterministic software rendering.
    assert "export QT_QUICK_BACKEND=software" in package_nix


# ---------------------------------------------------------------------------
# Coalescing high-frequency model/progress/telemetry updates
# ---------------------------------------------------------------------------

def test_stats_tracker_coalesces_burst_and_keeps_final_state(qapp):
    from crescent.ui.stats import StatsTracker

    tracker = StatsTracker()
    emissions = []
    tracker.changed.connect(lambda: emissions.append(True))
    for i in range(150):
        tracker.record_result({"capture": 1, "ocr": 2, "translate": 3,
                               "total": 6 + i})
    # First update is immediate; the rest of the burst is one trailing emit.
    assert len(emissions) <= 2
    assert tracker.reads == 150
    QTest.qWait(120)
    assert 1 <= len(emissions) <= 2
    assert tracker.reads == 150
    assert tracker.stageStats["total"]["last"] == 155
    assert tracker.sparkline[-1] == 155
    # Headless determinism: explicit flush publishes pending state.
    tracker.record_failure()
    assert tracker.flush() is True or not tracker._emit.pending
    assert tracker.dropped == 1 and tracker.errors == 1
    assert tracker.readability == pytest.approx(150 / 151)
    tracker.reset_session()


def test_provider_model_coalesces_row_changes_and_ignores_duplicate_status(qapp):
    from crescent.ui.models import ProviderModel

    model = ProviderModel(["google", "deepl"])
    emissions = []
    model.changed.connect(lambda: emissions.append(True))
    for i in range(60):
        model.setStatus("google", "ok" if i % 2 else "down", f"detail-{i}")
    assert len(emissions) <= 2
    QTest.qWait(100)
    assert 1 <= len(emissions) <= 2
    index = model.index(0, 0)
    assert model.data(index, ProviderModel.StatusRole) == "ok"  # 59 -> ok
    assert model.data(index, ProviderModel.DetailRole) == "detail-59"
    # Repeating an identical status must not emit a model update at all.
    before = len(emissions)
    assert model.setStatus("google", "ok", "detail-59")
    QTest.qWait(80)
    assert len(emissions) == before


def test_history_model_coalesces_bulk_edits_and_caches_provider_names(qapp):
    from crescent.history import History
    from crescent.ui.models import HistoryModel

    history = History(limit=20)
    model = HistoryModel(history)
    model.add("src", "dst", "google:cloud", "rapid")
    QTest.qWait(60)
    assert model.providerNames == ["google"]
    emissions = []
    model.changed.connect(lambda: emissions.append(True))
    for i in range(75):
        assert model.updateEntry(0, f"dst-{i}")
    assert len(emissions) <= 2
    QTest.qWait(100)
    assert 1 <= len(emissions) <= 2
    assert model.entryAt(0).dst == "dst-74"
    assert model.providerNames == ["google"]
    model.flush_changed()


def test_hook_thread_model_dedupes_and_coalesces_resets(qapp):
    from crescent.ui.models import HookThreadModel

    model = HookThreadModel()
    resets = []
    model.modelReset.connect(lambda: resets.append(True))

    def thread(preview, count=1):
        return SimpleNamespace(
            thread_id="t1", pid=9, name="Game", hook_code="HS4@1",
            address="0x1", ctx=0, ctx2=0, signature="s",
            selected=True, last_text=preview, preview=preview,
            count=count, last_time=1.0, backend="probe",
        )

    model.sync([thread("one")])
    assert len(resets) == 1
    # Identical snapshot is a no-op (no model reset at all).
    model.sync([thread("one")])
    assert len(resets) == 1
    for i in range(30):
        model.sync([thread(f"line-{i}", count=i + 1)])
    QTest.qWait(120)
    assert len(resets) <= 4
    assert model.rowCount() == 1
    idx = model.index(0, 0)
    assert model.data(idx, HookThreadModel.PreviewRole) == "line-29"
    assert model.data(idx, HookThreadModel.CountRole) == 30
    model.flush()


def test_controller_progress_notifications_are_coalesced(controller):
    ctrl = controller
    ctrl._request_id = 77
    ctrl._quick_job_id = 77
    ctrl._quick_job_path = ""
    ctrl._quick_message = ""
    ctrl._quick_progress = {"completed": 0, "total": 0,
                             "stage": "idle", "indeterminate": True}
    notifications = []
    ctrl.stateChanged.connect(lambda: notifications.append(True))
    ctrl._on_input_progress(77, {"completed": 0, "total": 100,
                                 "stage": "translating"})
    start = len(notifications)
    for i in range(1, 100):
        ctrl._on_input_progress(77, {"completed": i, "total": 100,
                                     "stage": "translating"})
    # Per-line churn is coalesced to at most one trailing notification.
    assert len(notifications) - start <= 1
    QTest.qWait(120)
    assert len(notifications) - start <= 2
    assert ctrl.quickTranslateCompleted == 99
    assert ctrl.quickTranslateTotal == 100
    assert "99/100" in ctrl.quickTranslateStatus
    ctrl._progress_changed.cancel()


# ---------------------------------------------------------------------------
# Blocking work is off the GUI thread and guarded
# ---------------------------------------------------------------------------

def test_hook_process_listing_is_async_and_guarded(controller, monkeypatch):
    from crescent.hook import wine_env

    started = threading.Event()
    release = threading.Event()
    worker_threads = []
    calls = {"n": 0}

    def fake_list(*_a, **_k):
        calls["n"] += 1
        n = calls["n"]
        worker_threads.append(threading.current_thread().ident)
        if n == 1:
            started.set()
            release.wait(3.0)
            return [SimpleNamespace(kind="native", engine_hint="",
                                    to_dict=lambda: {"pid": 111, "name": "stale"})]
        return [SimpleNamespace(kind="proton64", engine_hint="unity",
                                to_dict=lambda: {"pid": 222, "name": "fresh"})]

    monkeypatch.setattr(wine_env, "list_processes", fake_list)
    main_thread = threading.current_thread().ident
    t0 = time.monotonic()
    controller.refreshHookProcesses()
    assert time.monotonic() - t0 < 0.2, "process scan blocked the GUI thread"
    assert started.wait(2.0)
    # A newer refresh supersedes the slow first scan.
    controller.refreshHookProcesses()
    assert _wait_until(lambda: not controller.hookProcessesBusy
                       and controller.hookProcesses)
    assert controller.hookProcesses[0]["pid"] == 222
    assert controller.hookProcesses[0]["badge"] == "Proton 64"
    release.set()
    QTest.qWait(80)
    # Stale slow result must not overwrite the newer snapshot.
    assert controller.hookProcesses[0]["pid"] == 222
    assert all(tid != main_thread for tid in worker_threads)


def test_capability_probe_is_non_blocking_and_applied_on_gui_thread(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import crescent.capture.portal as portal_mod
    from crescent.ui.controller import AppController

    started = threading.Event()
    release = threading.Event()
    worker_threads = []
    real_diagnose = portal_mod.diagnose

    def gated_diagnose():
        worker_threads.append(threading.current_thread().ident)
        started.set()
        release.wait(4.0)
        return {"gi": True, "gate": True, "error": "",
                "worker": threading.current_thread().ident}

    monkeypatch.setattr(portal_mod, "diagnose", gated_diagnose)
    ctrl = AppController(headless=True)
    try:
        ctrl.processRequested.disconnect()
        # Constructor returned while the slow portal probe is still blocked.
        assert started.wait(2.0), "background capability probe never started"
        assert ctrl._portal_diagnosis.get("gate") is not True
        applied_threads = []
        ctrl.stateChanged.connect(
            lambda: applied_threads.append(threading.current_thread().ident))
        release.set()
        assert _wait_until(
            lambda: ctrl._portal_diagnosis.get("gate") is True, 4000)
        main_thread = threading.current_thread().ident
        assert worker_threads and worker_threads[-1] != main_thread
        # Late queued state application happened on the GUI thread.
        QTest.qWait(30)
        assert applied_threads and applied_threads[-1] == main_thread
    finally:
        release.set()
        monkeypatch.setattr(portal_mod, "diagnose", real_diagnose)
        ctrl.shutdown()
        qapp.processEvents()


def test_copy_text_native_clipboard_helper_is_async(controller, monkeypatch):
    import crescent.textio.clipboard as clipboard_mod

    started = threading.Event()
    release = threading.Event()
    written = []

    def slow_write(text):
        written.append(text)
        started.set()
        release.wait(3.0)
        return True

    monkeypatch.setattr(clipboard_mod, "write_clipboard", slow_write)
    t0 = time.monotonic()
    controller.copyText("hello async")
    assert time.monotonic() - t0 < 0.2
    assert started.wait(2.0)
    assert written == ["hello async"]
    release.set()
    QTest.qWait(40)


def test_hook_poll_is_offloaded_with_inflight_guard(controller):
    started = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def slow_poll():
        calls["n"] += 1
        started.set()
        release.wait(3.0)
        return []

    controller._hook = SimpleNamespace(
        backend=SimpleNamespace(poll=slow_poll, name="procmem"))
    controller._running = True
    t0 = time.monotonic()
    controller._poll_hook()
    assert time.monotonic() - t0 < 0.2
    # Repeated ticks while a scan is in flight must not start a second scan.
    controller._poll_hook()
    assert started.wait(2.0)
    assert calls["n"] == 1
    release.set()
    assert _wait_until(lambda: not controller._hook_poll_busy)
    assert calls["n"] == 1
    controller._running = False


# ---------------------------------------------------------------------------
# QML pages load lazily once and never reload in hot update paths
# ---------------------------------------------------------------------------

def _qml_dir() -> Path:
    from crescent.ui import app as app_module

    return Path(app_module.__file__).parent / "qml"


def test_qml_pages_are_lazy_cached_loaders_without_warnings(tmp_path):
    pytest.importorskip("PySide6.QtQml")
    root = Path(__file__).resolve().parents[1]
    script = r"""
import json, os, sys
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"
os.environ["QML_DISABLE_DISK_CACHE"] = "1"
os.environ["XDG_CONFIG_HOME"] = sys.argv[2]
from PySide6.QtCore import QObject, QUrl, qInstallMessageHandler
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

QQuickStyle.setStyle("Basic")
app = QApplication([])
from crescent.ui.controller import AppController
from crescent.ui.icons import CaptureImageProvider, IconProvider
from crescent.ui.theme import Colors, load_fonts
load_fonts()
controller = AppController(headless=True)
controller.processRequested.disconnect()
controller.colors.setFontFamily("Inter")
controller.colors.setMonoFamily("JetBrains Mono")
controller.colors.setDisplayFamily("Space Grotesk")
qmlRegisterSingletonInstance(AppController, "Crescent", 1, 0, "App", controller)
qmlRegisterSingletonInstance(Colors, "Crescent", 1, 0, "Colors", controller.colors)
engine = QQmlApplicationEngine()
engine.addImageProvider("icons", IconProvider())
engine.addImageProvider("capture", CaptureImageProvider(controller))
warnings = []
engine.warnings.connect(lambda items: warnings.extend(str(i.toString()) for i in items))
messages = []
def handler(mode, context, message):
    messages.append(str(message))
qInstallMessageHandler(handler)
engine.load(QUrl.fromLocalFile(str(Path(sys.argv[1]) / "Main.qml")))
assert engine.rootObjects(), warnings
window = engine.rootObjects()[0]

def find_obj(name):
    pending = [window.contentItem()]
    seen = set()
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if item.objectName() == name:
            return item
        pending.extend(item.childItems() if hasattr(item, "childItems") else [])
        pending.extend(item.children())
    return window.findChild(QObject, name)

loaders = [find_obj("pageLoader%d" % i) for i in range(5)]
assert all(loaders), loaders
assert loaders[0].property("item") is not None
assert loaders[1].property("item") is None
source1 = str(loaders[1].property("source"))
controller.setCurrentPage(1)
QTest.qWait(30)
profiles = loaders[1].property("item")
assert profiles is not None
profiles.setProperty("objectName", "probeLoadedProfiles")
# Navigate away and back: loader stays active and reuses the same item.
controller.setCurrentPage(0)
QTest.qWait(20)
controller.setCurrentPage(1)
QTest.qWait(20)
assert loaders[1].property("active") is True
assert str(loaders[1].property("source")) == source1
assert loaders[1].property("item").objectName() == "probeLoadedProfiles"
# Hot state/model updates must not reload the page loader.
for _ in range(40):
    controller.stateChanged.emit()
controller.history_model.add("s", "d", "google")
controller._stats.record_result({"total": 5})
QTest.qWait(60)
assert str(loaders[1].property("source")) == source1
assert loaders[1].property("item").objectName() == "probeLoadedProfiles"
controller.setCurrentPage(0)
QTest.qWait(20)
qml_warnings = [w for w in warnings]
qml_errors = [m for m in messages if "error" in m.lower() or "warning" in m.lower()]
controller.shutdown()
engine.deleteLater()
app.processEvents()
print(json.dumps({"warnings": qml_warnings, "messages": qml_errors}))
"""
    env = dict(os.environ)
    src = str(root / "src")
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"]
                               if env.get("PYTHONPATH") else "")
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QT_QUICK_BACKEND"] = "software"
    env["QML_DISABLE_DISK_CACHE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-c", script, str(_qml_dir()), str(tmp_path)],
        cwd=str(root), env=env, capture_output=True, text=True, timeout=120,
        check=False,
    )
    assert proc.returncode == 0, (
        f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    assert data["warnings"] == [], data
    assert data["messages"] == [], data
