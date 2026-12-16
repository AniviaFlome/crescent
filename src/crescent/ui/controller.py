"""AppController: the single QObject the QML UI talks to."""
from __future__ import annotations

import csv
import importlib.util
import json
import os
import platform
import queue
import shutil
import sys
import time
import weakref
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from threading import Event, Lock, Thread

from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QObject,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QDesktopServices, QGuiApplication

from .. import __version__
from ..capture.imagefile import IMAGE_EXTENSIONS, is_image_path
from ..capture.portal import PortalCapture, portal_available
from ..config import (
    _PROVIDER_OLLAMA_TYPES,
    _SECRET_FIELDS,
    PROFILE_NAME_MAX_LENGTH,
    AppConfig,
    Profile,
    ProviderConfig,
    _is_provider_secret_key,
    _normalize_enabled_plugin_ids,
    _parse_legacy_provider_name,
    config_dir,
    profile_name_is_valid,
    secrets_available,
)
from ..history import History
from ..i18n import apply_locale, normalize_locale_preference, resolve_locale, tr
from ..pipeline import CaptureService
from ..session import is_wayland_session
from ..textio.transmem import TranslationMemory
from .coalesce import CoalescedEmitter
from .editors import ProfileEditor, SettingsEditor
from .models import (
    HistoryFilterModel,
    HistoryModel,
    HookThreadModel,
    ProfileListModel,
    ProviderModel,
)
from .stats import StatsTracker
from .theme import Colors
from .worker import InputCancellation, PipelineWorker


class _BackgroundPump(QObject):
    """App-lifetime receiver that wakes the GUI thread for queued results."""

    pumpRequested = Signal()

    def __init__(self):
        super().__init__()
        self.pumpRequested.connect(
            self._pump, Qt.ConnectionType.QueuedConnection)

    @Slot()
    def _pump(self) -> None:
        _pump_background_controllers()


_bg_pump: _BackgroundPump | None = None
_bg_poll_controllers: dict[int, weakref.ReferenceType] = {}


def _pump_background_controllers() -> None:
    for key, ref in list(_bg_poll_controllers.items()):
        ctrl = ref()
        if ctrl is None:
            _bg_poll_controllers.pop(key, None)
            continue
        try:
            ctrl._drain_background_results()
        except Exception:
            _bg_poll_controllers.pop(key, None)
            continue
        if not ctrl._bg_callbacks:
            _bg_poll_controllers.pop(key, None)


def _notify_background_pump() -> None:
    pump = _bg_pump
    if pump is not None:
        try:
            pump.pumpRequested.emit()
        except Exception:
            pass


def _register_background_controller(ctrl) -> None:
    global _bg_pump
    if QCoreApplication.instance() is None:
        return
    if _bg_pump is None:
        _bg_pump = _BackgroundPump()
    _bg_poll_controllers[id(ctrl)] = weakref.ref(ctrl)


def _unregister_background_controller(ctrl) -> None:
    _bg_poll_controllers.pop(id(ctrl), None)


@contextmanager
def _overlay_batch(ov):
    """Collapse a multi-field overlay update into one child round-trip.

    The GTK layer-shell child acknowledges every JSON line, so applying ~27
    fields one by one costs ~27 synchronous round-trips on the GUI thread.
    Backends without batching (the in-process Qt fallback) just run inline.
    A dead overlay child must never abort a profile/settings switch.
    """
    batch = getattr(ov, "batch", None)
    try:
        if callable(batch):
            with batch():
                yield
        else:
            yield
    except Exception:
        pass


def _await_worker_exit(thread: QThread, worker: PipelineWorker) -> None:
    # Keep both wrappers alive after their controller is destroyed. This
    # non-daemon waiter also prevents interpreter teardown destroying a live
    # QThread; only this background thread can wait without a time limit.
    thread.wait()
    thread.deleteLater()


def _safe_portal_close(portal) -> None:
    try:
        portal.close()
    except Exception:
        pass


_WORKER_IMPORTS_WARMED = False


def _warm_worker_imports() -> None:
    """Import the heavy OCR native stack on the main thread once.

    PySide's import hook + Qt's worker QThread interact badly with the first
    cold import of the numpy/cv2/onnxruntime stack while the GUI event loop is
    running (it can stall for many seconds). Warming it once on the main thread
    keeps the background worker configure fast; all diagnostics probes still
    run off-thread.
    """
    global _WORKER_IMPORTS_WARMED
    if _WORKER_IMPORTS_WARMED:
        return
    _WORKER_IMPORTS_WARMED = True
    try:
        import rapidocr_onnxruntime  # noqa: F401 — warm the native stack
    except Exception:
        pass


FILE_TRANSLATION_EXTENSIONS = (
    ".txt", ".md", ".markdown", ".json", ".lrc", ".srt", ".vtt",
    ".ass", ".ssa",
)

# Probe fields produced off-thread and cached for the immediate capability
# snapshot so repeated refreshes do not flicker or re-run filesystem probes.
_CAPABILITY_PROBE_KEYS = (
    "screenshot_available", "grim", "slurp", "layer_shell", "rapid_ok",
    "manga_ok", "tess_ok", "onnx_detail", "monitors", "monitor_labels",
    "mss_detail", "preload_lib", "frida_ok", "wine_bin", "cc", "ptrace",
)


def _hook_process_rows(procs) -> list[dict]:
    """Format process listings for the hook UI (pure, worker-safe)."""
    rows = []
    for p in (procs or [])[:80]:
        if p.kind in ("proton64", "wine64"):
            badge = "Proton 64"
        elif p.kind in ("proton32", "wine32"):
            badge = "Proton 32"
        elif p.engine_hint:
            badge = f"Native · {p.engine_hint}"
        else:
            badge = "Native"
        d = p.to_dict()
        d["badge"] = badge
        rows.append(d)
    return rows


def _empty_quick_progress(stage: str = "idle") -> dict:
    return {
        "completed": 0,
        "total": 0,
        "stage": stage,
        "indeterminate": False,
    }


def _initial_hook_setup_report() -> dict:
    """Cheap baseline hook report; full file validation runs in worker."""
    try:
        from ..hook.setup import (
            detect_flatpak,
            flatpak_guidance,
            flatpak_guidance_text,
            flatpak_sandbox_capabilities,
        )
        flatpak = bool(detect_flatpak())
        guidance = flatpak_guidance() if flatpak else {}
        guidance_text = flatpak_guidance_text() if flatpak else ""
        sandbox_caps = flatpak_sandbox_capabilities()
    except Exception:
        flatpak = False
        guidance = {}
        guidance_text = ""
        sandbox_caps = {}
    empty_backend = {
        "name": "", "ok": False, "usable": False, "roots": [],
        "preferred_root": "", "found": {}, "arch": {}, "missing": [],
        "missing_files": [], "missing_text": "", "issues": [],
        "issues_text": "", "guidance": [], "guidance_text": "",
    }
    return {
        "flatpak": flatpak,
        "sandboxed": flatpak,
        "sandbox": sandbox_caps.get("sandbox", "flatpak" if flatpak else "none"),
        "sandbox_capabilities": sandbox_caps,
        "host_helper_ready": bool(sandbox_caps.get("host_helper_ready")),
        "wine_path": "",
        "wine_available": False,
        "bundled_bridge": {},
        "lunahook": dict(empty_backend),
        "textractor": dict(empty_backend),
        "ready": False,
        "summary": ("Checking hook engines…" if not flatpak
                    else "Flatpak sandbox: host-side hook setup required"),
        "flatpak_guidance": guidance,
        "flatpak_guidance_text": guidance_text,
        "guidance_text": guidance_text,
    }


def _compose_capability_entries(data: dict) -> list[dict]:
    """Pure capability-entry assembly (safe on a background thread)."""
    wayland = bool(data.get("wayland"))
    monitors = list(data.get("monitors") or [])
    hook_setup = data.get("hook_setup_report") or {}
    caps: list[dict] = [
        {"name": "ScreenCast portal", "ok": bool(data.get("portal_available")),
         "tier": "core",
         "detail": "PyGObject + GStreamer" if data.get("portal_available") else "Not available",
         "hint": ""},
        {"name": "Screenshot portal", "ok": bool(data.get("screenshot_available")),
         "tier": "core",
         "detail": "Available" if data.get("screenshot_available") else "Not available",
         "hint": ""},
        {"name": "grim", "ok": bool(data.get("grim")), "tier": "core",
         "detail": data.get("grim") or "Not installed", "hint": ""},
        {"name": "slurp", "ok": bool(data.get("slurp")), "tier": "core",
         "detail": data.get("slurp") or "Not installed", "hint": ""},
        {"name": "GTK layer-shell", "ok": bool(data.get("layer_shell")),
         "tier": "core",
         "detail": "Overlay above fullscreen" if data.get("layer_shell") else "Qt fallback",
         "hint": ""},
        {"name": "RapidOCR", "ok": bool(data.get("rapid_ok")), "tier": "core",
         "detail": "Primary engine" if data.get("rapid_ok") else "Not installed",
         "hint": ""},
        {"name": "onnxruntime", "ok": bool(data.get("rapid_ok")), "tier": "core",
         "detail": data.get("onnx_detail") or ("Not available" if not data.get("rapid_ok") else ""),
         "hint": ""},
        {"name": "MangaOCR", "ok": bool(data.get("manga_ok")), "tier": "optional",
         "detail": "Fallback engine" if data.get("manga_ok") else "Not installed",
         "hint": ""},
        {"name": "Tesseract", "ok": bool(data.get("tess_ok")), "tier": "optional",
         "detail": "Available" if data.get("tess_ok") else "Not installed",
         "hint": ""},
        {"name": "OCR.space", "ok": bool(data.get("ocrspace_key")),
         "tier": "optional",
         "detail": "API key set" if data.get("ocrspace_key") else "No API key",
         "hint": ""},
        {"name": "Google Vision", "ok": bool(data.get("gvision_key")),
         "tier": "optional",
         "detail": "API key set" if data.get("gvision_key") else "No API key",
         "hint": ""},
        {"name": "X11 monitors (mss)", "ok": bool(monitors),
         "tier": "optional" if wayland else "core",
         "detail": data.get("mss_detail") or "Not available", "hint": ""},
    ]
    if data.get("argos_ok"):
        count = int(data.get("argos_installed_count") or 0)
        argos_detail = (f"Offline provider · {count} pair(s)" if count
                        else "Offline provider installed")
        argos_hint = ""
    else:
        argos_detail = "Not installed"
        argos_hint = str(data.get("argos_error") or "") or (
            "Optional offline provider: enable the Argos extra or Nix withArgos variant")
    caps.append({
        "name": "Argos Translate", "ok": bool(data.get("argos_ok")),
        "tier": "optional", "detail": argos_detail, "hint": argos_hint,
    })
    local_engines = list(data.get("tts_engines") or [])
    tts_detail = ", ".join(local_engines) if local_engines else "Not installed"
    tts_hint = "" if local_engines else (
        "Install espeak-ng, speech-dispatcher (spd-say), or Piper for offline speech")
    caps.extend([
        {"name": "TTS", "ok": bool(local_engines), "tier": "optional",
         "detail": tts_detail, "hint": tts_hint},
        {"name": "Piper TTS", "ok": bool(data.get("piper_available")),
         "tier": "optional",
         "detail": "Installed" if data.get("piper_available") else "Not installed",
         "hint": data.get("piper_hint") or ""},
        {"name": "edge-tts", "ok": bool(data.get("edge_available")),
         "tier": "optional",
         "detail": "Installed (online)" if data.get("edge_available") else "Not installed",
         "hint": data.get("edge_hint") or ""},
    ])
    preload_lib = data.get("preload_lib")
    frida_ok = bool(data.get("frida_ok"))
    wine_bin = data.get("wine_bin")
    cc = data.get("cc")
    setup = hook_setup or {}
    flatpak = bool(setup.get("flatpak"))
    sandbox_caps = setup.get("sandbox_capabilities") or {}
    flatpak_hint = str(setup.get("flatpak_guidance_text") or "")
    if not flatpak_hint:
        flatpak_hint = str(sandbox_caps.get("guidance_text") or "")
    luna = setup.get("lunahook") or {}
    tr = setup.get("textractor") or {}
    luna_files_ok = bool(luna.get("ok"))
    tr_files_ok = bool(tr.get("ok"))
    luna_ok = bool(luna.get("usable")) and not flatpak
    tr_ok = bool(tr.get("usable")) and not flatpak
    if flatpak:
        luna_detail = "Blocked by Flatpak sandbox"
        tr_detail = "Blocked by Flatpak sandbox"
        proton_detail = "Blocked by Flatpak sandbox"
        preload_detail = "Blocked by Flatpak sandbox"
        frida_detail = "Blocked by Flatpak sandbox"
        luna_hint = tr_hint = proton_hint = flatpak_hint
    else:
        if luna_ok:
            luna_detail = "Ready"
        elif luna_files_ok and not wine_bin:
            luna_detail = "Files OK; Wine missing"
        else:
            luna_detail = "Not configured"
        if tr_ok:
            tr_detail = "Ready"
        elif tr_files_ok and not wine_bin:
            tr_detail = "Files OK; Wine missing"
        else:
            tr_detail = "Not configured"
        proton_detail = wine_bin or "Not installed"
        preload_detail = str(preload_lib) if preload_lib else (
            "Available" if cc else "Not available")
        frida_detail = "Installed" if frida_ok else "Not installed"
        luna_hint = str(luna.get("guidance_text") or "") if not luna_ok else ""
        tr_hint = str(tr.get("guidance_text") or "") if not tr_ok else ""
        proton_hint = ""
    ptrace = data.get("ptrace")
    caps.extend([
        {"name": "Hook: LD_PRELOAD",
         "ok": (not flatpak) and (preload_lib is not None or bool(cc)),
         "tier": "optional", "detail": preload_detail,
         "hint": flatpak_hint if flatpak else ""},
        {"name": "Hook: Frida", "ok": (not flatpak) and frida_ok,
         "tier": "optional", "detail": frida_detail,
         "hint": flatpak_hint if flatpak else ""},
        {"name": "Hook: Proton", "ok": (not flatpak) and bool(wine_bin),
         "tier": "optional", "detail": proton_detail, "hint": proton_hint},
        {"name": "Hook: LunaHook", "ok": luna_ok, "tier": "optional",
         "detail": luna_detail, "hint": luna_hint},
        {"name": "Hook: TextractorCLI", "ok": tr_ok, "tier": "optional",
         "detail": tr_detail, "hint": tr_hint},
        {"name": "Linux ptrace_scope",
         "ok": ptrace in (None, 0), "tier": "optional",
         "detail": f"Restricted (ptrace_scope={ptrace})" if (ptrace is not None and ptrace >= 1) else "Unrestricted",
         "hint": ""},
    ])
    if flatpak:
        helper_ready = bool(
            sandbox_caps.get("host_helper_ready")
            if sandbox_caps else setup.get("host_helper_ready"))
        sandbox_summary = str(sandbox_caps.get("summary") or "")
        if helper_ready:
            sandbox_detail = "Host hook helper ready (flatpak-spawn --host)"
        elif sandbox_caps.get("host_helper_available"):
            sandbox_detail = "Host helper present; flatpak-spawn unavailable"
        else:
            sandbox_detail = "OCR-first sandbox; use host helper or Nix fallback for hooks"
        if sandbox_summary:
            sandbox_detail = f"{sandbox_detail} — {sandbox_summary}"
        caps.append({
            "name": "Flatpak sandbox",
            "ok": helper_ready,
            "tier": "optional",
            "detail": sandbox_detail,
            "hint": flatpak_hint or str(sandbox_caps.get("guidance_text") or ""),
        })
    caps.extend(list(data.get("dict_caps") or []))
    return caps


def _spec_installed(name: str) -> bool:
    """Cheap import-free module presence probe (safe on worker threads)."""
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _probe_capabilities_worker(inputs: dict, ctx: dict | None = None) -> dict:
    """Collect slow/optional capability probes off the GUI thread.

    All modules/callables are resolved on the GUI thread and passed in
    ``ctx`` so this worker performs file/probe I/O only: importing modules from
    a secondary thread while Qt's event loop is running is slow/flaky with
    PySide6's import hook.
    """
    ctx = ctx or {}
    data = dict(inputs)
    # Hook setup report (filesystem checks).
    try:
        build_hook_setup_report = ctx.get("build_hook_setup_report")
        report = build_hook_setup_report(
            str(inputs.get("hook_lunahook_dir") or ""),
            str(inputs.get("hook_textractor_dir") or ""),
        )
        data["hook_setup_report"] = report.to_dict()
    except Exception as exc:
        data["hook_setup_report"] = {
            "flatpak": False, "sandboxed": False, "sandbox": "none",
            "sandbox_capabilities": {}, "host_helper_ready": False,
            "lunahook": {"ok": False, "usable": False, "missing": [],
                         "issues": [], "found": {}, "guidance_text": ""},
            "textractor": {"ok": False, "usable": False, "missing": [],
                           "issues": [], "found": {}, "guidance_text": ""},
            "bundled_bridge": {}, "ready": False,
            "summary": f"Hook setup check failed: {exc}",
            "flatpak_guidance": {}, "flatpak_guidance_text": "",
            "guidance_text": "",
        }
    try:
        # GTK/gi typelibs are safe to stat without importing Gtk off-thread.
        find_typelib = ctx.get("find_typelib")
        data["layer_shell"] = bool(
            _spec_installed("gi") and callable(find_typelib)
            and find_typelib("Gtk-3.0.typelib")
            and find_typelib("GtkLayerShell-0.1.typelib"))
    except Exception:
        data["layer_shell"] = False
    rapid_ok = _spec_installed("rapidocr_onnxruntime")
    manga_ok = _spec_installed("manga_ocr")
    data["rapid_ok"] = bool(rapid_ok)
    data["manga_ok"] = bool(manga_ok)
    onnx_detail = "Not available"
    if rapid_ok and _spec_installed("onnxruntime"):
        try:
            mod = sys.modules.get("onnxruntime")
            if mod is not None and callable(getattr(mod, "get_available_providers", None)):
                onnx_detail = ", ".join(mod.get_available_providers())
            else:
                onnx_detail = "Available"
        except Exception:
            onnx_detail = "Available"
    data["onnx_detail"] = onnx_detail
    try:
        data["tess_ok"] = bool(shutil.which("tesseract"))
    except Exception:
        data["tess_ok"] = False
    # Monitor enumeration touches X11; only probe on X11 sessions with a
    # display (Wayland/headless/CI keeps an empty deterministic cache).
    monitors: list[dict] = []
    if inputs.get("has_display") and not inputs.get("wayland"):
        try:
            list_mss_monitors = ctx.get("list_mss_monitors")
            monitors = list_mss_monitors() if callable(list_mss_monitors) else []
        except Exception:
            monitors = []
    data["monitors"] = monitors
    labels: list[str] = []
    for m in monitors:
        label = str(m.get("name") or m.get("model") or "").strip()
        if label and label not in labels:
            labels.append(label)
    data["monitor_labels"] = labels
    mss_installed = _spec_installed("mss")
    if monitors:
        mss_detail = f"{max(0, len(monitors) - 1)} monitor(s)"
    elif mss_installed and inputs.get("wayland"):
        mss_detail = "Not available on Wayland"
    elif mss_installed:
        mss_detail = "No X11 display"
    else:
        mss_detail = "Not installed"
    data["mss_detail"] = mss_detail
    try:
        portal_diagnose = ctx.get("portal_diagnose")
        data["portal_diagnosis"] = (
            portal_diagnose() if callable(portal_diagnose) else {})
    except Exception as exc:
        data["portal_diagnosis"] = {"error": f"diagnose failed: {exc}"}
    try:
        screenshot_available = ctx.get("screenshot_available")
        data["screenshot_available"] = bool(
            screenshot_available() if callable(screenshot_available) else False)
    except Exception:
        data["screenshot_available"] = False
    try:
        data["grim"] = shutil.which("grim")
        data["slurp"] = shutil.which("slurp")
    except Exception:
        data["grim"] = data["slurp"] = None
    try:
        if inputs.get("argos_status") in ("ready", "error"):
            argos_ok = bool(inputs.get("argos_available"))
            argos_error = str(inputs.get("argos_error") or "")
        else:
            argos_diag = ctx.get("argos_diag")
            argos_info = (argos_diag(import_check=False) if callable(argos_diag)
                          else {"available": False, "error": ""})
            argos_ok = bool(argos_info.get("available"))
            argos_error = str(argos_info.get("error") or "")
        data["argos_ok"] = argos_ok
        data["argos_error"] = argos_error
    except Exception:
        data["argos_ok"] = bool(inputs.get("argos_available"))
        data["argos_error"] = str(inputs.get("argos_error") or "")
    try:
        tts_speak_mod = ctx.get("tts_speak_mod")
        tts_voices_mod = ctx.get("tts_voices_mod")
        if tts_speak_mod is None or tts_voices_mod is None:
            raise RuntimeError("tts probes unavailable")
        local_engines = tts_speak_mod.available_engines()
        piper_ok = bool(tts_voices_mod.piper_available())
        edge_ok = bool(tts_voices_mod.edge_tts_available())
        data["tts_engines"] = list(local_engines)
        data["tts_available_engines"] = list(local_engines) + (["edge-tts"] if edge_ok else [])
        data["tts_optional"] = {
            "piper": {"available": piper_ok,
                      "error": "" if piper_ok else tts_voices_mod.PIPER_MISSING_MESSAGE},
            "edge-tts": {"available": edge_ok,
                         "error": "" if edge_ok else tts_voices_mod.MISSING_EDGE_TTS_MESSAGE},
        }
        data["piper_available"] = piper_ok
        data["edge_available"] = edge_ok
        data["piper_hint"] = "" if piper_ok else tts_voices_mod.PIPER_MISSING_MESSAGE
        data["edge_hint"] = "" if edge_ok else tts_voices_mod.MISSING_EDGE_TTS_MESSAGE
    except Exception:
        pass
    try:
        dict_service = ctx.get("dict_service")
        if dict_service is None:
            raise RuntimeError("dict probe unavailable")
        path = str(inputs.get("dict_jmdict_path") or "") or None
        snap = dict_service.diagnostics(jmdict_path=path)
        if isinstance(snap, dict):
            data["dict_status"] = snap
            data["dict_caps"] = list(dict_service.capabilities_from_status(snap))
    except Exception as exc:
        data["dict_status"] = {
            "source": inputs.get("dict_source") or "auto",
            "jmdict": {"available": False, "entries": None, "error": str(exc)},
            "yomitan": {"count": 0, "dictionaries": []},
            "tokenizer": {"available": False, "error": str(exc), "hint": ""},
        }
        try:
            dict_service = ctx.get("dict_service")
            data["dict_caps"] = list(
                dict_service.capabilities_from_status(data["dict_status"])
                if dict_service is not None else [])
        except Exception:
            data["dict_caps"] = []
    try:
        read_ptrace_scope = ctx.get("read_ptrace_scope")
        find_preload_library = ctx.get("find_preload_library")
        data["preload_lib"] = (
            find_preload_library() if callable(find_preload_library) else None)
        data["frida_ok"] = _spec_installed("frida")
        data["wine_bin"] = shutil.which("wine") or shutil.which("wine64")
        data["cc"] = shutil.which("cc") or shutil.which("gcc")
        data["ptrace"] = (
            read_ptrace_scope() if callable(read_ptrace_scope) else None)
    except Exception:
        data.setdefault("preload_lib", None)
        data.setdefault("frida_ok", False)
        data.setdefault("wine_bin", None)
        data.setdefault("cc", None)
        data.setdefault("ptrace", None)
    data["capabilities"] = _compose_capability_entries(data)
    return data


class AppController(QObject):
    _WORKER_SHUTDOWN_WAIT_MS = 3000
    _ONBOARDING_STEPS = 5
    _ONBOARDING_HOTKEY_KEYS = (
        "hotkey_region", "hotkey_capture", "hotkey_pause",
        "hotkey_overlay", "hotkey_palette", "hotkey_minimize",
    )
    _ONBOARDING_SETTING_KEYS = (
        "src_lang", "dst_lang", "global_hotkey",
    ) + _ONBOARDING_HOTKEY_KEYS
    # UI state
    stateChanged = Signal()
    activeProfileChanged = Signal()
    hotkeyCaptureChanged = Signal()
    translationReady = Signal()
    errorRaised = Signal(str, str)
    captureSkipped = Signal(str)
    toastRequested = Signal(str)
    profilesChanged = Signal()
    historyChanged = Signal()
    translationMemoryChanged = Signal()
    providersChanged = Signal()
    pluginsChanged = Signal()
    cacheChanged = Signal()
    argosChanged = Signal()
    ttsChanged = Signal()
    piperChanged = Signal()
    ollamaModelsChanged = Signal()
    selfTestStage = Signal(str, bool, int, str)
    navigateTo = Signal(int)
    captureImageChanged = Signal()
    settingsSaved = Signal()
    shortcutsChanged = Signal()
    minimizeRequested = Signal()
    toggleWindowRequested = Signal()
    activateRequested = Signal()
    quitRequested = Signal()
    trayChanged = Signal()

    # worker requests
    configureRequested = Signal(object, object)
    processRequested = Signal(int, object, object, bool)
    providerCheckRequested = Signal(str, str, str, str)
    providerDraftProviders = Signal(object)
    pluginDraftEnabled = Signal(object)
    pluginsListRequested = Signal(int, object)
    ollamaModelsRequested = Signal(str)
    cacheStatsRequested = Signal(int)
    cacheClearRequested = Signal(int)
    argosListRequested = Signal(int)
    argosInstallRequested = Signal(int, str, str)
    argosRemoveRequested = Signal(int, str, str)
    argosCancelRequested = Signal()
    ttsSpeakRequested = Signal(int, str, object)
    ttsStopRequested = Signal()
    ttsVoicesRequested = Signal(int, str)
    piperListRequested = Signal(int)
    piperDownloadRequested = Signal(int, str, str)
    piperImportRequested = Signal(int, str, str)
    piperRemoveRequested = Signal(int, str)
    piperCancelRequested = Signal()
    selfTestRequested = Signal(object)
    compareRequested = Signal(int, str, str, str, object)
    onboardingTestRequested = Signal(int, object)
    resetStateRequested = Signal()
    triggerResetRequested = Signal()
    inputRequested = Signal(int, object)
    translationMemoryImportRequested = Signal(int, str, str, str)
    translationMemoryExportRequested = Signal(int, str, str, str)
    translationMemoryStatsRequested = Signal(int, str)
    dictLookupRequested = Signal(int, str)
    dictStatusRequested = Signal(int)
    dictDownloadRequested = Signal(int, bool)
    dictImportRequested = Signal(int, str)
    dictRemoveRequested = Signal(int, str)
    ankiSendRequested = Signal(int, object)
    ankiTestRequested = Signal(int, object)
    _hookSearchReady = Signal(object)
    _profileWatchReady = Signal(int, object)
    _cacheStatsRefreshRequested = Signal()

    def __init__(self, headless: bool = False, parent=None):
        super().__init__(parent)
        self.headless = bool(headless)
        self.cfg = AppConfig.load()
        try:
            apply_locale(getattr(self.cfg, "locale", "system"))
        except Exception:
            pass
        if getattr(self.cfg, "_migrated", False):
            try:
                self.cfg.save()
                self.cfg._migrated = False  # type: ignore[attr-defined]
            except Exception:
                pass
        self.profile = Profile.load(self.cfg.active_profile)
        self.history = History(limit=self.cfg.history_limit)
        self.history.load()
        tm_path = str(getattr(self.cfg, "translation_memory_path", "") or "")
        self.translation_memory = TranslationMemory(tm_path or None)

        self.history_model = HistoryModel(self.history, self)
        self.history_filter = HistoryFilterModel(self)
        self.history_filter.setSourceModel(self.history_model)
        self.history_filter.setNewestFirst(True)
        self.recent_history = HistoryFilterModel(self)
        self.recent_history.setSourceModel(self.history_model)
        self.recent_history.setSessionOnly(True)
        self.recent_history.setNewestFirst(False)
        self.recent_history.resetSession()
        self.profiles_model = ProfileListModel(self.cfg.active_profile, self)
        self._ensure_profile_order()
        self._providers = ProviderModel(parent=self)
        self._providers.setInstances(self.cfg.effective_providers())
        self._settings = SettingsEditor(self.cfg, self)
        self._profile_editor = ProfileEditor(self.profile, self.cfg, self)
        self._colors = Colors(self)
        self._stats = StatsTracker(self)
        self._colors.setFlavor(self.cfg.theme)
        self._colors.setAccent(self.cfg.accent)
        self._settings.valuesChanged.connect(self._sync_theme_preview)
        self._profile_editor.dirtyChanged.connect(
            self._sync_profile_dirty_indicator)

        self.portal = None if self.headless else (PortalCapture() if portal_available() else None)
        self._portal_pinned_profile = ""
        self.overlay = None

        self._wayland = is_wayland_session()
        self._running = False
        self._busy = False
        self._stage = "idle"
        self._request_id = 0
        self._pending_once = False
        # Trigger mode: a burst is polling the region until the frame
        # settles (Luna's trigger + wait-for-stable method).
        self._trigger_active = False
        self._trigger_seq = 0
        self._missed_tick = False
        self._pending_trigger = False
        # GlobalShortcuts portal binding (opt-in global hotkey).
        self._global_portal_lock = Lock()
        self._global_portal = None
        self._global_binding = False
        self._global_bind_seq = 0
        self._global_trigger_seq = ""
        self._x11_hotkeys = None
        self._x11_trigger_key: tuple | None = None
        self._global_hotkey_status = ""
        self._hotkey_capture_active = False
        self._input_cancel: InputCancellation | None = None
        self._shutdown_done = False
        # Quick translate panel state. Quick jobs share the same worker input
        # contract as clipboard/file/image actions, with their own request id
        # tracking so cancel/progress never leak into normal capture state.
        self._quick_translate_visible = False
        self._quick_job_id: int | None = None
        self._quick_kind = ""
        self._quick_job_path = ""
        self._quick_status = ""
        self._quick_error = ""
        self._quick_message = ""
        self._quick_src = ""
        self._quick_dst = ""
        self._quick_provider = ""
        self._quick_progress = _empty_quick_progress()

        self._last_src = ""
        self._last_dst = ""
        self._last_provider = ""
        self._last_src_lang = ""
        self._last_conf = 0.0
        self._last_latency = 0
        self._last_partial_errors: list[str] = []
        self._capture_lock = Lock()
        self._last_capture_png = b""
        self._pending_capture: tuple[bytes, int, int] | None = None
        self._capture_image = None
        self._capture_image_rev = -1
        self._capture_revision = 0
        self._capture_w = 0
        self._capture_h = 0
        self._ocr_boxes: list[dict] = []
        self._capture_backend = ""
        self._ocr_engine = ""
        self._overlay_backend = "none"
        self._overlay_visible = False
        self._shown: tuple[str, str, str] = ("", "", "")
        self._shown_blocks: list[dict] = []
        self._error_text = ""
        self._error_log: list[tuple[float, str, str]] = []
        self._context: list[str] = []
        self._current_page = 0
        self._settings_page = 0
        self._tray_available = False
        self._region_stale_muted = False
        # Guided onboarding wizard state. Legacy configs with onboarding_done
        # set (or existing pre-wizard configs migrated on load) start done so
        # upgraded users are never forced through setup. New-schema configs
        # distinguish "skipped" from "completed": onboarding_done is only the
        # legacy umbrella flag, never a reason to mark a skipped install as
        # completed on restart.
        if getattr(self.cfg, "onboarding_wizard_version", 0):
            self._onboarding_completed = bool(
                getattr(self.cfg, "onboarding_completed", False))
        else:
            self._onboarding_completed = bool(
                getattr(self.cfg, "onboarding_completed", False)
                or getattr(self.cfg, "onboarding_done", False))
        self._onboarding_skipped = bool(
            getattr(self.cfg, "onboarding_skipped", False))
        self._onboarding_done = bool(
            self._onboarding_completed or self._onboarding_skipped)
        try:
            self._onboarding_step = max(
                0, min(4, int(getattr(self.cfg, "onboarding_step", 0) or 0)))
        except (TypeError, ValueError):
            self._onboarding_step = 0
        self._onboarding_test_id = 0
        self._onboarding_test_running = False
        self._onboarding_test_cancel: InputCancellation | None = None
        self._onboarding_test_src = ""
        self._onboarding_test_dst = ""
        self._onboarding_test_provider = ""
        self._onboarding_test_error = ""
        self._onboarding_hotkey_error = ""
        self._ollama_status = "unknown"
        self._ollama_models: list[str] = []
        self._provider_test_results: dict[str, dict] = {}
        self._provider_test_snapshots: dict[str, list[dict]] = {}
        self._cache_stats_id = 0
        self._cache_clear_id = 0
        self._cache_clearing = False
        self._tm_import_id = 0
        self._tm_export_id = 0
        self._tm_stats_id = 0
        self._cache_stats: dict = {
            "memory_entries": 0,
            "memory_limit": 2000,
            "disk_entries": None,
            "disk_present": False,
            "disk_bytes": 0,
            "hits": 0,
            "misses": 0,
            "schema_version": 2,
            "enabled": False,
            "available": False,
            "status": "ready" if self.cfg.use_trans_cache else "disabled",
        }
        self._plugins_request_id = 0
        self._plugins_entries: list[dict] = []
        self._plugins_diagnostics: list[str] = []
        self._plugins_directory = ""
        self._plugins_busy = False
        self._argos_list_id = 0
        self._argos_install_id = 0
        self._argos_remove_id = 0
        self._argos_busy = False
        self._argos_operation = ""
        self._argos_progress = 0.0
        self._argos_stage = ""
        self._argos_installed_pairs: list[dict] = []
        self._argos_installed_packages: list[dict] = []
        try:
            from ..translate.argos import diagnostics as _argos_diagnostics
            _argos_info = _argos_diagnostics(import_check=False)
        except Exception as _argos_exc:
            _argos_info = {
                "available": False,
                "installed": False,
                "error": str(_argos_exc),
                "pairs": [],
            }
        self._argos_available = bool(_argos_info.get("available"))
        self._argos_status = "unknown" if self._argos_available else "missing"
        self._argos_error = (
            "" if self._argos_available
            else str(_argos_info.get("error") or ""))
        try:
            from ..tts import voices as _tts_voices_mod
            _tts_diag = _tts_voices_mod.engine_diagnostics()
            _piper_available = _tts_voices_mod.piper_available()
            _piper_managed_dir = str(_tts_voices_mod.piper_voices_dir())
            _piper_base_url = (os.environ.get("CRESCENT_PIPER_BASE_URL")
                               or "").strip() or getattr(
                _tts_voices_mod, "DEFAULT_PIPER_BASE_URL", "")
        except Exception:
            _tts_diag = {
                "engines": [], "available_engines": [], "optional": {}}
            _piper_available = False
            _piper_managed_dir = ""
            _piper_base_url = ""
        self._tts_voices: list[dict] = []
        self._tts_engines = [
            str(e) for e in (_tts_diag.get("engines") or [])]
        self._tts_available_engines = [
            str(e) for e in (_tts_diag.get("available_engines") or [])]
        self._tts_optional = dict(_tts_diag.get("optional") or {})
        self._tts_speaking = False
        self._tts_error = ""
        self._tts_voices_id = 0
        self._tts_speak_id = 0
        self._piper_voices: list[dict] = []
        self._piper_available = bool(_piper_available)
        self._piper_busy = False
        self._piper_operation = ""
        self._piper_progress = 0.0
        self._piper_stage = ""
        self._piper_error = ""
        self._piper_status = "unknown"
        self._piper_managed_dir = str(_piper_managed_dir or "")
        self._piper_cache_dir = ""
        self._piper_base_url = str(_piper_base_url or "")
        self._piper_list_id = 0
        self._piper_download_id = 0
        self._piper_import_id = 0
        self._piper_remove_id = 0
        self._self_test: dict[str, dict] = {}
        self._self_test_running = False
        self._capabilities: list[dict] = []
        self._diagnostics_report = ""
        self._portal_available = portal_available()
        self._layer_shell = False
        self._ocr_available = False
        self._overlay_overlap = False
        self._app_overlap = False
        self._overlap_muted = False
        self._app_overlap_muted = False
        self._all_results: list[dict] = []
        self._compare_id = 0
        self._hook = None
        self._hook_last = ""
        self._hook_poll_busy = False
        self._hook_poll_gen = 0
        self._hook_processes_token = 0
        self._hook_processes_busy = False
        self._hook_processes: list[dict] = []
        self._hook_threads_model = HookThreadModel(self)
        self._hook_search_results: list[dict] = []
        self._pending_hook_text: str | None = None
        self._hook_setup_report: dict = {}
        self._profile_autoswitch_last_sig: tuple | None = None
        self._profile_autoswitch_busy = False
        self._profile_autoswitch_seq = 0
        self._profile_autoswitch_internal = False
        self._clipboard_watcher = None
        self._dict_results: list[dict] = []
        self._dict_query = ""
        self._dict_req_id = 0
        self._dict_status: dict = {}
        self._dict_busy = False
        self._dict_operation = ""
        self._dict_error = ""
        self._dict_status_id = 0
        self._dict_download_id = 0
        self._dict_import_id = 0
        self._dict_remove_id = 0
        self._dict_lookup_busy = False
        self._dict_lookup_error = ""
        self._dict_panel_visible = False
        self._anki_req_id = 0
        self._anki_test_req_id = 0
        self._anki_test_busy = False
        self._anki_test_ok = False
        self._anki_test_status = ""
        self._anki_send_busy = False
        self._anki_send_ok = False
        self._anki_send_status = ""
        self._override_error = ""
        self._overlay_quick_open = False
        self._api = None
        self._blur_hooked = False
        self._auto_hide_seq = 0
        self._monitors_cache: list[dict] = []
        self._portal_diagnosis: dict = {}
        self._capability_probe_cache: dict = {}
        self._capabilities_generation = 0
        self._bg_seq = 0
        self._bg_callbacks: dict[int, tuple] = {}
        self._bg_shutdown = Event()
        self._autosave_lock = Lock()

        # Worker thread ----------------------------------------------------
        self._thread = QThread(self)
        self._worker = PipelineWorker(self._wayland)
        self._worker.moveToThread(self._thread)
        self._thread.finished.connect(self._worker.deleteLater)
        self.configureRequested.connect(self._worker.configure)
        self._hookSearchReady.connect(self._on_hook_search_results)
        self.processRequested.connect(self._worker.process)
        self.providerCheckRequested.connect(self._worker.checkProvider)
        self.providerDraftProviders.connect(self._worker.setProviderDraft)
        self.pluginDraftEnabled.connect(self._worker.setPluginDraft)
        self.pluginsListRequested.connect(self._worker.listPlugins)
        self.ollamaModelsRequested.connect(self._worker.listOllamaModels)
        self.cacheStatsRequested.connect(self._worker.cacheStats)
        self.cacheClearRequested.connect(self._worker.clearCache)
        self.argosListRequested.connect(self._worker.listArgos)
        self.argosInstallRequested.connect(self._worker.installArgos)
        self.argosRemoveRequested.connect(self._worker.removeArgos)
        self.argosCancelRequested.connect(self._worker.cancelArgos)
        self.ttsSpeakRequested.connect(self._worker.speakTts)
        self.ttsStopRequested.connect(self._worker.cancelTtsSpeech)
        self.ttsVoicesRequested.connect(self._worker.listTtsVoices)
        self.piperListRequested.connect(self._worker.listPiperVoices)
        self.piperDownloadRequested.connect(self._worker.downloadPiperVoice)
        self.piperImportRequested.connect(self._worker.importPiperVoice)
        self.piperRemoveRequested.connect(self._worker.removePiperVoice)
        self.piperCancelRequested.connect(self._worker.cancelPiperOperation)
        self.selfTestRequested.connect(self._worker.selfTest)
        self.compareRequested.connect(self._worker.compareAll)
        self.resetStateRequested.connect(self._worker.resetTranslationState)
        self.triggerResetRequested.connect(self._worker.resetTriggerState)
        self.inputRequested.connect(self._worker.translateInput)
        self.onboardingTestRequested.connect(self._worker.translateInput)
        self.translationMemoryImportRequested.connect(
            self._worker.importTranslationMemory)
        self.translationMemoryExportRequested.connect(
            self._worker.exportTranslationMemory)
        self.translationMemoryStatsRequested.connect(
            self._worker.translationMemoryStats)
        self.dictLookupRequested.connect(self._worker.lookupWord)
        self.dictStatusRequested.connect(self._worker.dictStatus)
        self.dictDownloadRequested.connect(self._worker.downloadJmdict)
        self.dictImportRequested.connect(self._worker.importYomitan)
        self.dictRemoveRequested.connect(self._worker.removeYomitan)
        self.ankiSendRequested.connect(self._worker.sendAnki)
        self.ankiTestRequested.connect(self._worker.testAnki)
        self._worker.stageChanged.connect(self._on_stage)
        self._worker.resultReady.connect(self._on_result)
        self._worker.failed.connect(self._on_failed)
        self._worker.skipped.connect(self._on_skipped)
        self._worker.providerStatus.connect(self._on_provider_status)
        self._worker.ollamaModels.connect(self._on_ollama_models)
        self._worker.cacheStatsReady.connect(self._on_cache_stats)
        self._worker.cacheClearReady.connect(self._on_cache_cleared)
        self._worker.argosListReady.connect(self._on_argos_list)
        self._worker.argosInstallReady.connect(self._on_argos_install_ready)
        self._worker.argosRemoveReady.connect(self._on_argos_remove_ready)
        self._worker.argosProgress.connect(self._on_argos_progress)
        self._worker.pluginsListReady.connect(self._on_plugins_list)
        self._worker.selfTestStage.connect(self._on_self_test)
        self._worker.compareReady.connect(self._on_compare)
        self._worker.inputReady.connect(self._on_input_result)
        self._worker.inputProgress.connect(self._on_input_progress)
        self._worker.translationMemoryImportReady.connect(
            self._on_tm_import_ready)
        self._worker.translationMemoryExportReady.connect(
            self._on_tm_export_ready)
        self._worker.translationMemoryStatsReady.connect(
            self._on_tm_stats_ready)
        self._worker.dictReady.connect(self._on_dict_result)
        self._worker.dictStatusReady.connect(self._on_dict_status)
        self._worker.dictDownloadReady.connect(self._on_dict_download_ready)
        self._worker.dictImportReady.connect(self._on_dict_import_ready)
        self._worker.dictRemoveReady.connect(self._on_dict_remove_ready)
        self._worker.ankiReady.connect(self._on_anki_result)
        self._worker.ankiTestReady.connect(self._on_anki_test_result)
        self._worker.ttsVoicesReady.connect(self._on_tts_voices)
        self._worker.ttsSpeakReady.connect(self._on_tts_speak_ready)
        self._worker.piperListReady.connect(self._on_piper_list)
        self._worker.piperProgress.connect(self._on_piper_progress)
        self._worker.piperDownloadReady.connect(self._on_piper_download_ready)
        self._worker.piperImportReady.connect(self._on_piper_import_ready)
        self._worker.piperRemoveReady.connect(self._on_piper_remove_ready)
        self._thread.start()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._history_save_timer = QTimer(self)
        self._history_save_timer.setSingleShot(True)
        self._history_save_timer.timeout.connect(self._save_history_async)
        self._profile_watch_timer = QTimer(self)
        self._profile_watch_timer.setInterval(2000)
        self._profile_watch_timer.timeout.connect(self._trigger_profile_autoswitch)
        self._profileWatchReady.connect(self._on_profile_autoswitch_result)
        self._bg_results: queue.Queue[tuple[int, str, bool, object]] = queue.Queue()
        self._progress_changed = CoalescedEmitter(
            self, "stateChanged", interval_ms=40)
        self._argos_progress_changed = CoalescedEmitter(
            self, "argosChanged", interval_ms=50)
        self._piper_progress_changed = CoalescedEmitter(
            self, "piperChanged", interval_ms=50)
        self._cache_stats_emitter = CoalescedEmitter(
            self, "_cacheStatsRefreshRequested", interval_ms=1000)
        self._cacheStatsRefreshRequested.connect(self.refreshCacheStats)

        # Seed the cheap baseline first so onboarding/capability UI is never
        # empty, then probe the slow/optional stack off the GUI thread.
        _warm_worker_imports()
        self._hook_setup_report = _initial_hook_setup_report()
        self._refresh_capabilities()
        self._configure_worker()
        self.refreshPlugins()
        if self._argos_available:
            self.refreshArgosModels()

    def _save_history_async(self) -> None:
        """Flush history off the GUI thread without losing write ordering."""
        if self._shutdown_done:
            return
        lock = self._autosave_lock
        history = self.history

        def _write() -> None:
            try:
                with lock:
                    history.save()
            except Exception:
                pass

        try:
            Thread(target=_write,
                   name="crescent-history-save", daemon=True).start()
        except Exception:
            _write()

    # ==================================================================
    # Background task helper (daemon thread -> queued GUI result)
    # ==================================================================
    def _run_background(self, kind: str, fn, *, on_ok=None, on_error=None,
                        guard=None, name: str | None = None) -> int:
        """Run blocking I/O/probing off the GUI thread.

        ``fn`` executes on a daemon thread and must not touch QML/Qt widgets.
        Its result is posted to a plain queue; the app-lifetime pump drains it
        on the GUI thread and applies it only when ``guard`` still holds.
        """
        self._bg_seq += 1
        token = self._bg_seq
        self._bg_callbacks[token] = (guard, on_ok, on_error)
        results = self._bg_results
        shutdown = self._bg_shutdown

        def _work() -> None:
            try:
                value = fn()
                ok = True
            except Exception as exc:
                value = str(exc) or type(exc).__name__
                ok = False
            try:
                # Plain queue only: the GUI-thread pump drains results, so
                # daemon threads never touch Qt objects or retain the
                # controller wrapper (destroying it off-thread crashes Qt).
                if not shutdown.is_set():
                    results.put((token, kind, ok, value))
                    _notify_background_pump()
            except Exception:
                pass

        try:
            _register_background_controller(self)
            Thread(target=_work,
                   name=name or f"crescent-{kind}", daemon=True).start()
        except Exception as exc:
            self._bg_callbacks.pop(token, None)
            if on_error is not None:
                on_error(str(exc))
        return token

    def _drain_background_results(self) -> None:
        while True:
            try:
                token, kind, ok, payload = self._bg_results.get_nowait()
            except queue.Empty:
                break
            del kind
            if self._shutdown_done:
                self._bg_callbacks.pop(token, None)
                continue
            entry = self._bg_callbacks.pop(token, None)
            if entry is None:
                continue
            guard, on_ok, on_error = entry
            try:
                if guard is not None and not guard():
                    continue
                if ok:
                    if on_ok is not None:
                        on_ok(payload)
                elif on_error is not None:
                    on_error(payload)
            except Exception:
                pass

    # ==================================================================
    # Properties: state
    # ==================================================================
    @Property("QVariantList", notify=stateChanged)
    def hookProcesses(self):
        return self._hook_processes

    @Property(bool, notify=stateChanged)
    def hookAttached(self) -> bool:
        try:
            return bool(self._hook is not None and getattr(
                self._hook.backend, "status", None) is not None and
                self._hook.backend.status.attached)
        except Exception:
            return False

    @Property(str, notify=stateChanged)
    def hookStatusText(self) -> str:
        try:
            if self._hook is not None:
                st = self._hook.backend.status
                if getattr(st, "attached", False):
                    return f"{st.process or ''} ({st.pid or ''})".strip()
        except Exception:
            pass
        return "detached"

    @Property(str, notify=stateChanged)
    def localePreference(self) -> str:
        return normalize_locale_preference(getattr(self.cfg, "locale", "system"))

    @Property(str, notify=stateChanged)
    def locale(self) -> str:
        return self.localePreference

    @Property(str, notify=stateChanged)
    def resolvedLocale(self) -> str:
        return resolve_locale(self.localePreference)

    @Property(int, notify=stateChanged)
    def extraRegionCount(self) -> int:
        try:
            return len(getattr(self.profile, "extra_regions", None) or [])
        except Exception:
            return 0

    @Property(str, notify=stateChanged)
    def gameExe(self) -> str:
        try:
            return str(getattr(self.profile, "game_exe", "") or "")
        except Exception:
            return ""

    @Property(str, notify=stateChanged)
    def gameNotes(self) -> str:
        try:
            return str(getattr(self.profile, "game_notes", "") or "")
        except Exception:
            return ""

    @Property(str, notify=stateChanged)
    def hookCodesText(self) -> str:
        try:
            return "\n".join(getattr(self.profile, "hook_codes", None) or [])
        except Exception:
            return ""

    @Property(str, notify=stateChanged)
    def inputMode(self) -> str:
        try:
            return self.cfg.input_mode_for(self.profile)
        except Exception:
            return "ocr"

    @Property(QObject, constant=True)
    def hookThreads(self):
        return self._hook_threads_model

    @Property(int, notify=stateChanged)
    def hookThreadCount(self) -> int:
        return self._hook_threads_model.totalCount

    @Property(str, notify=stateChanged)
    def hookSelectedName(self) -> str:
        if self._hook is None:
            return ""
        sel = [t.name for t in self._hook.registry.selected_threads() if t.name]
        return ", ".join(sel[:2]) + (f" (+{len(sel) - 2})" if len(sel) > 2 else "")

    @Property("QVariantList", notify=stateChanged)
    def hookSearchResults(self):
        return self._hook_search_results

    @Property(str, notify=stateChanged)
    def hookBackendActive(self) -> str:
        try:
            if self._hook is not None:
                st = self._hook.backend.status
                return str(getattr(st, "backend", "") or getattr(self._hook.backend, "name", "") or "")
        except Exception:
            pass
        return ""

    @Property("QVariantMap", notify=stateChanged)
    def hookSetupReport(self) -> dict:
        return dict(self._hook_setup_report or {})

    @Property(bool, notify=stateChanged)
    def profileAutoSwitch(self) -> bool:
        return bool(getattr(self.cfg, "profile_auto_switch", True))

    @Property("QVariantList", notify=stateChanged)
    def dictResults(self):
        return self._dict_results

    @Property(str, notify=stateChanged)
    def dictQuery(self) -> str:
        return self._dict_query

    @Property(str, notify=stateChanged)
    def dictSource(self) -> str:
        try:
            from ..dict.service import normalize_source
            return normalize_source(getattr(self.cfg, "dict_source", "auto"))
        except Exception:
            return "auto"

    @Property("QVariantList", notify=stateChanged)
    def dictSourceChoices(self) -> list[str]:
        return ["auto", "offline", "jmdict", "yomitan", "jisho"]

    @Property("QVariantMap", notify=stateChanged)
    def dictStatus(self) -> dict:
        return dict(self._dict_status or {})

    @Property(bool, notify=stateChanged)
    def dictBusy(self) -> bool:
        return bool(self._dict_busy)

    @Property(str, notify=stateChanged)
    def dictOperation(self) -> str:
        return str(self._dict_operation or "")

    @Property(str, notify=stateChanged)
    def dictError(self) -> str:
        return str(self._dict_error or "")

    @Property(bool, notify=stateChanged)
    def dictJmdictAvailable(self) -> bool:
        return bool((self._dict_status.get("jmdict") or {}).get("available"))

    @Property(str, notify=stateChanged)
    def dictJmdictDetail(self) -> str:
        jm = self._dict_status.get("jmdict") or {}
        if not jm.get("available"):
            return str(jm.get("error") or tr("Not downloaded", "AppController"))
        entries = jm.get("entries")
        source = jm.get("source", "jmdict")
        if entries is None:
            return tr("Downloaded · {source}", "AppController").format(source=source)
        return tr("{entries} entries · {source}", "AppController").format(
            entries=entries, source=source)

    @Property(bool, notify=stateChanged)
    def dictOfflineAvailable(self) -> bool:
        jm = bool((self._dict_status.get("jmdict") or {}).get("available"))
        ym = int((self._dict_status.get("yomitan") or {}).get("count") or 0)
        return jm or ym > 0

    @Property("QVariantList", notify=stateChanged)
    def yomitanDictionaries(self) -> list[dict]:
        try:
            return list((self._dict_status.get("yomitan") or {}).get(
                "dictionaries") or [])
        except Exception:
            return []

    @Property(bool, notify=stateChanged)
    def dictTokenizerAvailable(self) -> bool:
        return bool((self._dict_status.get("tokenizer") or {}).get("available"))

    @Property(bool, notify=stateChanged)
    def dictTokenizerEnabled(self) -> bool:
        return bool(getattr(self.cfg, "dict_tokenizer", True))

    @Property(bool, notify=stateChanged)
    def dictLookupBusy(self) -> bool:
        return bool(self._dict_lookup_busy)

    @Property(str, notify=stateChanged)
    def dictLookupError(self) -> str:
        return str(self._dict_lookup_error or "")

    @Property(bool, notify=stateChanged)
    def dictPanelVisible(self) -> bool:
        return bool(self._dict_panel_visible)

    @Property(str, notify=stateChanged)
    def translationOverrideError(self) -> str:
        return str(self._override_error or "")

    @Property(bool, notify=stateChanged)
    def ankiTestBusy(self) -> bool:
        return bool(self._anki_test_busy)

    @Property(bool, notify=stateChanged)
    def ankiTestOk(self) -> bool:
        return bool(self._anki_test_ok)

    @Property(str, notify=stateChanged)
    def ankiTestStatus(self) -> str:
        return str(self._anki_test_status or "")

    @Property(bool, notify=stateChanged)
    def ankiSendBusy(self) -> bool:
        return bool(self._anki_send_busy)

    @Property(bool, notify=stateChanged)
    def ankiSendOk(self) -> bool:
        return bool(self._anki_send_ok)

    @Property(str, notify=stateChanged)
    def ankiSendStatus(self) -> str:
        return str(self._anki_send_status or "")

    @Property(bool, notify=stateChanged)
    def networkRunning(self) -> bool:
        try:
            return bool(self._api is not None and self._api.running)
        except Exception:
            return False

    @Property(bool, notify=stateChanged)
    def running(self) -> bool:
        return self._running

    @Property(bool, notify=stateChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(str, notify=stateChanged)
    def stage(self) -> str:
        return self._stage

    @Property(str, notify=stateChanged)
    def ocrAutoMode(self) -> str:
        return self._auto_mode()

    @Property(str, notify=stateChanged)
    def lastSrc(self) -> str:
        return self._last_src

    @Property(str, notify=stateChanged)
    def lastDst(self) -> str:
        return self._last_dst

    @Property(str, notify=stateChanged)
    def lastProvider(self) -> str:
        return self._last_provider

    @Property(str, notify=stateChanged)
    def lastSrcLang(self) -> str:
        return self._last_src_lang

    @Property(float, notify=stateChanged)
    def lastConfidence(self) -> float:
        return self._last_conf

    @Property("QVariantList", notify=stateChanged)
    def lastPartialErrors(self) -> list[str]:
        return list(self._last_partial_errors)

    @Property(int, notify=stateChanged)
    def lastLatencyMs(self) -> int:
        return self._last_latency

    @Property(int, notify=stateChanged)
    def lastCaptureRevision(self) -> int:
        return self._capture_revision

    @Property(int, notify=stateChanged)
    def captureWidth(self) -> int:
        return self._capture_w

    @Property(int, notify=stateChanged)
    def captureHeight(self) -> int:
        return self._capture_h

    @Property("QVariantList", notify=stateChanged)
    def ocrBoxes(self):
        return self._ocr_boxes

    @Property(str, notify=stateChanged)
    def captureBackend(self) -> str:
        return self._capture_backend

    @Property(str, notify=stateChanged)
    def ocrEngine(self) -> str:
        return self._ocr_engine

    @Property(str, notify=stateChanged)
    def overlayBackend(self) -> str:
        return self._overlay_backend

    @Property(bool, notify=stateChanged)
    def overlayVisible(self) -> bool:
        return self.overlay is not None and self._overlay_visible

    @Property(bool, notify=stateChanged)
    def overlayQuickControlsVisible(self) -> bool:
        return bool(self._overlay_quick_open)

    @Property(int, notify=stateChanged)
    def overlayFontPt(self) -> int:
        return max(8, self._ov_int("overlay_font_pt", 14))

    @Property(str, notify=stateChanged)
    def overlayAnchor(self) -> str:
        return self._ov_str("overlay_anchor", "above") or "above"

    @Property("QStringList", notify=stateChanged)
    def monitorNames(self) -> list[str]:
        names = ["auto"]
        for label in self._monitors_cache:
            if label and label not in names:
                names.append(label)
        return names

    @Property(bool, notify=hotkeyCaptureChanged)
    def hotkeyCaptureActive(self) -> bool:
        return self._hotkey_capture_active

    @Slot(bool)
    def setHotkeyCaptureActive(self, active: bool) -> None:
        val = bool(active)
        if self._hotkey_capture_active != val:
            self._hotkey_capture_active = val
            self.hotkeyCaptureChanged.emit()

    @Property(str, notify=stateChanged)
    def globalHotkeyStatus(self) -> str:
        return self._global_hotkey_status

    @Property(bool, notify=stateChanged)
    def globalHotkeyBound(self) -> bool:
        with self._global_portal_lock:
            return self._global_portal is not None or self._x11_hotkeys is not None

    @Property(bool, notify=stateChanged)
    def selfTestRunning(self) -> bool:
        return self._self_test_running

    @Property(str, notify=stateChanged)
    def ttsTarget(self) -> str:
        return str(getattr(self.cfg, "tts_target", "translation") or "translation").lower()

    @Property(bool, notify=stateChanged)
    def portalAvailable(self) -> bool:
        return self._portal_available

    @Property(bool, constant=True)
    def wayland(self) -> bool:
        return bool(self._wayland)

    @Property(bool, notify=stateChanged)
    def portalPinned(self) -> bool:
        try:
            return bool(self.portal is not None and getattr(self.portal, "stream", None) is not None)
        except Exception:
            return False

    @Property(str, notify=stateChanged)
    def portalSourceTitle(self) -> str:
        try:
            s = getattr(self.portal, "stream", None) if self.portal is not None else None
            return str(getattr(s, "title", "") or getattr(s, "name", "") or "")
        except Exception:
            return ""

    @Property(str, notify=stateChanged)
    def portalSourceType(self) -> str:
        try:
            s = getattr(self.portal, "stream", None) if self.portal is not None else None
            return str(getattr(s, "source_type", "") or "")
        except Exception:
            return ""

    @Property(bool, notify=stateChanged)
    def layerShellAvailable(self) -> bool:
        return self._layer_shell

    @Property(bool, notify=stateChanged)
    def ocrAvailable(self) -> bool:
        return self._ocr_available

    @Property(str, notify=stateChanged)
    def ollamaStatus(self) -> str:
        return self._ollama_status

    @Property(str, notify=stateChanged)
    def errorText(self) -> str:
        return self._error_text

    @Property(str, notify=stateChanged)
    def activeProfile(self) -> str:
        return self.profile.name

    @Property(str, notify=stateChanged)
    def regionText(self) -> str:
        return self._profile_editor.regionText

    @Property(bool, notify=stateChanged)
    def regionValid(self) -> bool:
        return self.profile.region.valid()

    @Property(bool, notify=stateChanged)
    def captureRegionAvailable(self) -> bool:
        """True when the main region or any extra region is capturable.

        Mirrors the worker's region checks (valid main region or any extra
        region with w/h > 10): an extra-region-only profile is a valid capture
        target even when the main region was never drawn.
        """
        try:
            if self.profile.region.valid():
                return True
        except Exception:
            pass
        try:
            return any(
                int((r or {}).get("w", 0)) > 10
                and int((r or {}).get("h", 0)) > 10
                for r in (getattr(self.profile, "extra_regions", None) or []))
        except Exception:
            return False

    @Property(bool, notify=stateChanged)
    def regionWindowLocal(self) -> bool:
        try:
            return bool(getattr(self.profile, "region_window_local", False))
        except Exception:
            return False

    def _region_stale_now(self) -> bool:
        """True when the saved region belongs to a different source type.

        Window-local coordinates only make sense for a pinned window; global
        coordinates only make sense for a monitor or desktop capture. Using
        the wrong pair silently crops the wrong pixels (often our own window).
        """
        try:
            if not self.profile.region.valid() and not self.profile.all_regions():
                return False
        except Exception:
            return False
        local = self.regionWindowLocal
        if self.portalPinned:
            return (self._portal_source() == "window") != local
        # No pinned portal source: desktop/grim coordinates are screen-global.
        return local

    @Property(bool, notify=stateChanged)
    def regionStale(self) -> bool:
        return not self._region_stale_muted and self._region_stale_now()

    @Property(int, notify=stateChanged)
    def contextCount(self) -> int:
        return len(self._context)

    @Property(int, notify=stateChanged)
    def currentPage(self) -> int:
        return self._current_page

    @Property(int, notify=stateChanged)
    def settingsPage(self) -> int:
        return self._settings_page

    @Property(bool, notify=stateChanged)
    def onboardingVisible(self) -> bool:
        return not (
            self._onboarding_done
            or self._onboarding_completed
            or self._onboarding_skipped)

    @Property(bool, notify=stateChanged)
    def onboardingCompleted(self) -> bool:
        return self._onboarding_completed

    @Property(bool, notify=stateChanged)
    def onboardingSkipped(self) -> bool:
        return self._onboarding_skipped

    @Property(int, notify=stateChanged)
    def onboardingStep(self) -> int:
        return self._onboarding_step

    @Property(int, constant=True)
    def onboardingStepCount(self) -> int:
        return 5

    @Property("QVariantList", notify=stateChanged)
    def onboardingCapabilities(self):
        return self._capabilities

    @Property(bool, notify=stateChanged)
    def onboardingTestRunning(self) -> bool:
        return self._onboarding_test_running

    @Property(str, notify=stateChanged)
    def onboardingTestSrc(self) -> str:
        return self._onboarding_test_src

    @Property(str, notify=stateChanged)
    def onboardingTestDst(self) -> str:
        return self._onboarding_test_dst

    @Property(str, notify=stateChanged)
    def onboardingTestProvider(self) -> str:
        return self._onboarding_test_provider

    @Property(str, notify=stateChanged)
    def onboardingTestError(self) -> str:
        return self._onboarding_test_error

    @Property(str, notify=stateChanged)
    def onboardingHotkeyError(self) -> str:
        return self._onboarding_hotkey_error

    # -- Quick translate panel -------------------------------------------
    @Property(bool, notify=stateChanged)
    def quickTranslateVisible(self) -> bool:
        return bool(self._quick_translate_visible)

    @Property(bool, notify=stateChanged)
    def quickTranslateBusy(self) -> bool:
        return self._quick_job_id is not None

    @Property(str, notify=stateChanged)
    def quickTranslateKind(self) -> str:
        return self._quick_kind

    @Property(str, notify=stateChanged)
    def quickTranslateStatus(self) -> str:
        return self._quick_status

    @Property(str, notify=stateChanged)
    def quickTranslateError(self) -> str:
        return self._quick_error

    @Property(str, notify=stateChanged)
    def quickTranslateMessage(self) -> str:
        return self._quick_message

    @Property(str, notify=stateChanged)
    def quickTranslateSrc(self) -> str:
        return self._quick_src

    @Property(str, notify=stateChanged)
    def quickTranslateDst(self) -> str:
        return self._quick_dst

    @Property(str, notify=stateChanged)
    def quickTranslateProvider(self) -> str:
        return self._quick_provider

    @Property("QVariantMap", notify=stateChanged)
    def quickTranslateProgress(self) -> dict:
        return dict(self._quick_progress)

    @Property(int, notify=stateChanged)
    def quickTranslateCompleted(self) -> int:
        try:
            return max(0, int(self._quick_progress.get("completed", 0)))
        except (TypeError, ValueError):
            return 0

    @Property(int, notify=stateChanged)
    def quickTranslateTotal(self) -> int:
        try:
            return max(0, int(self._quick_progress.get("total", 0)))
        except (TypeError, ValueError):
            return 0

    @Property(bool, notify=stateChanged)
    def overlayOverlapsRegion(self) -> bool:
        return self._overlay_overlap

    @Property(bool, notify=stateChanged)
    def captureOverlapsApp(self) -> bool:
        return bool(getattr(self, "_app_overlap", False))

    @Property("QVariantList", notify=stateChanged)
    def allTranslations(self):
        return self._all_results

    @Property("QVariantList", notify=stateChanged)
    def capabilities(self):
        return self._capabilities

    @Property("QVariantMap", notify=stateChanged)
    def selfTest(self):
        return self._self_test

    @Property(str, notify=stateChanged)
    def diagnosticsReport(self) -> str:
        return self._diagnostics_report

    @Property("QStringList", notify=ollamaModelsChanged)
    def ollamaModels(self):
        return self._ollama_models

    @Property("QStringList", notify=providersChanged)
    def providerNames(self):
        return self._providers.names

    @Property("QStringList", notify=providersChanged)
    def enabledProviderNames(self):
        return self._providers.enabledNames

    @Property("QVariantMap", notify=providersChanged)
    def providerTestResults(self) -> dict:
        return dict(self._provider_test_results)

    @Property("QVariantList", notify=providersChanged)
    def activeChain(self):
        """Applied (saved) ordered enabled provider chain, secret-free."""
        return self._active_chain_entries()

    @Property(str, notify=providersChanged)
    def activeChainText(self) -> str:
        entries = self._active_chain_entries()
        if not entries:
            return tr("No active providers", "AppController")
        parts = []
        for entry in entries:
            label = str(entry.get("name") or "")
            ptype = str(entry.get("type") or "")
            model = str(entry.get("model") or "")
            detail = ptype
            if model:
                detail = f"{detail} · {model}" if detail else model
            parts.append(f"{label} ({detail})" if detail else label)
        return " → ".join(parts)

    @Property("QStringList", notify=providersChanged)
    def providerDiagnostics(self):
        try:
            return list(self.cfg.provider_diagnostics)
        except Exception:
            return []

    @Property("QStringList", notify=providersChanged)
    def providerWarnings(self):
        return self.providerDiagnostics

    @Property("QVariantList", notify=pluginsChanged)
    def plugins(self) -> list[dict]:
        """Secret-free plugin listing (disabled metadata + enabled providers)."""
        out: list[dict] = []
        for entry in self._plugins_entries:
            item = dict(entry)
            item["providers"] = [dict(p) for p in (entry.get("providers") or [])
                                 if isinstance(p, dict)]
            out.append(item)
        return out

    @Property("QStringList", notify=pluginsChanged)
    def pluginDiagnostics(self) -> list[str]:
        return list(self._plugins_diagnostics)

    @Property(bool, notify=pluginsChanged)
    def pluginsBusy(self) -> bool:
        return bool(self._plugins_busy)

    @Property(str, notify=pluginsChanged)
    def pluginsDirectory(self) -> str:
        return self._plugins_directory or str(config_dir() / "plugins")

    @Property("QStringList", notify=pluginsChanged)
    def enabledPlugins(self) -> list[str]:
        return self._draft_enabled_plugins()

    @Property("QVariantMap", notify=cacheChanged)
    def cacheStats(self) -> dict:
        return dict(self._cache_stats)

    @Property(bool, notify=cacheChanged)
    def cacheClearing(self) -> bool:
        return bool(self._cache_clearing)

    @Property(bool, notify=argosChanged)
    def argosAvailable(self) -> bool:
        return bool(self._argos_available)

    @Property("QVariantList", notify=argosChanged)
    def argosInstalledPairs(self) -> list[dict]:
        return [dict(pair) for pair in self._argos_installed_pairs]

    @Property("QVariantList", notify=argosChanged)
    def argosInstalledPackages(self) -> list[dict]:
        return [dict(pkg) for pkg in self._argos_installed_packages]

    @Property(bool, notify=argosChanged)
    def argosBusy(self) -> bool:
        return bool(self._argos_busy)

    @Property(float, notify=argosChanged)
    def argosProgress(self) -> float:
        return float(self._argos_progress)

    @Property(str, notify=argosChanged)
    def argosError(self) -> str:
        return str(self._argos_error)

    @Property(str, notify=argosChanged)
    def argosStatus(self) -> str:
        return str(self._argos_status)

    @Property(str, notify=argosChanged)
    def argosStage(self) -> str:
        return str(self._argos_stage)

    @Property(str, notify=argosChanged)
    def argosOperation(self) -> str:
        return str(self._argos_operation)

    # -- TTS / Piper voice manager ----------------------------------------
    @Property("QVariantList", notify=ttsChanged)
    def ttsVoices(self) -> list[dict]:
        return [dict(v) for v in self._tts_voices if isinstance(v, dict)]

    @Property("QStringList", notify=ttsChanged)
    def ttsEngines(self) -> list[str]:
        return list(self._tts_engines)

    @Property("QStringList", notify=ttsChanged)
    def ttsAvailableEngines(self) -> list[str]:
        return list(self._tts_available_engines)

    @Property("QVariantMap", notify=ttsChanged)
    def ttsEngineStatus(self) -> dict:
        return dict(self._tts_optional)

    @Property(bool, notify=ttsChanged)
    def ttsSpeaking(self) -> bool:
        return bool(self._tts_speaking)

    @Property(str, notify=ttsChanged)
    def ttsError(self) -> str:
        return str(self._tts_error or "")

    @Property(str, notify=ttsChanged)
    def ttsStatusSummary(self) -> str:
        parts: list[str] = []
        local = self._tts_engines or []
        parts.append(tr("Local: ", "AppController") + (
            ", ".join(local) if local else tr("none detected", "AppController")))
        optional = self._tts_optional or {}
        for key, label in (("piper", "Piper"), ("edge-tts", "edge-tts")):
            info = optional.get(key)
            if isinstance(info, dict):
                if info.get("available"):
                    parts.append(tr("{label}: available", "AppController").format(
                        label=label))
                else:
                    parts.append(tr("{label}: {error}", "AppController").format(
                        label=label,
                        error=info.get("error") or tr("not installed", "AppController")))
            else:
                try:
                    from ..tts import voices as _voices_mod
                    if key == "piper":
                        ok = bool(_voices_mod.piper_available())
                        err = "" if ok else _voices_mod.PIPER_MISSING_MESSAGE
                    else:
                        ok = bool(_voices_mod.edge_tts_available())
                        err = "" if ok else _voices_mod.MISSING_EDGE_TTS_MESSAGE
                except Exception:
                    ok, err = False, ""
                parts.append(tr("{label}: ", "AppController").format(label=label) + (
                    tr("available", "AppController")
                    if ok else (err or tr("not installed", "AppController"))))
        return " · ".join(parts)

    @Property("QVariantList", notify=piperChanged)
    def piperVoices(self) -> list[dict]:
        return [dict(v) for v in self._piper_voices if isinstance(v, dict)]

    @Property(bool, notify=piperChanged)
    def piperAvailable(self) -> bool:
        return bool(self._piper_available)

    @Property(bool, notify=piperChanged)
    def piperBusy(self) -> bool:
        return bool(self._piper_busy)

    @Property(float, notify=piperChanged)
    def piperProgress(self) -> float:
        return float(self._piper_progress)

    @Property(str, notify=piperChanged)
    def piperError(self) -> str:
        return str(self._piper_error or "")

    @Property(str, notify=piperChanged)
    def piperStatus(self) -> str:
        return str(self._piper_status or "")

    @Property(str, notify=piperChanged)
    def piperStage(self) -> str:
        return str(self._piper_stage or "")

    @Property(str, notify=piperChanged)
    def piperOperation(self) -> str:
        return str(self._piper_operation or "")

    @Property(str, notify=piperChanged)
    def piperManagedDir(self) -> str:
        return str(self._piper_managed_dir or "")

    @Property(str, notify=piperChanged)
    def piperBaseUrl(self) -> str:
        return str(self._piper_base_url or "")

    @Property(str, constant=True)
    def version(self) -> str:
        return __version__

    @Property("QStringList", constant=True)
    def languages(self) -> list[str]:
        # Selectable translation languages (Auto is source-only and is added
        # by the source pickers themselves).
        from ..languages import LANGUAGES
        return list(LANGUAGES)

    @Property("QVariantList", constant=True)
    def contextPresets(self) -> list[dict]:
        from ..context_presets import list_context_presets
        return list_context_presets()

    @Slot(str, str)
    def applyContextPreset(self, preset_id: str, target: str = "settings") -> None:
        from ..context_presets import get_context_preset
        preset = get_context_preset(preset_id)
        if preset is None:
            self.toastRequested.emit(tr("Unknown context preset", 'AppController'))
            return
        editor = self._profile_editor if (target or "").strip().lower() == "profile" else self._settings
        editor.setValue("game_context_enabled", True)
        editor.setValue("game_context", preset["context"])
        self.toastRequested.emit(tr('Applied preset: {arg0}', 'AppController').format(arg0=(preset['name'])))

    @Property(bool, constant=True)
    def secretsEncrypted(self) -> bool:
        """Whether API keys are encrypted at rest (cryptography installed)."""
        return secrets_available()

    @Property("QVariantMap", notify=shortcutsChanged)
    def shortcuts(self) -> dict:
        """Applied in-app shortcuts; empty string disables the binding."""
        def pick(name: str, default: str) -> str:
            val = getattr(self.cfg, name, None)
            if val is None:
                return default
            return str(val).strip()

        capture_key = pick("hotkey_capture", "F8")
        return {
            "capture": capture_key,
            "trigger": capture_key,
            "pause": pick("hotkey_pause", "F9"),
            "overlay": pick("hotkey_overlay", "F10"),
            "region": pick("hotkey_region", "F7"),
            "palette": pick("hotkey_palette", "Ctrl+K"),
            "minimize": pick("hotkey_minimize", "Ctrl+M"),
        }

    @Property(bool, constant=True)
    def startMinimized(self) -> bool:
        return bool(self.cfg.start_minimized)

    @Property(bool, notify=trayChanged)
    def trayAvailable(self) -> bool:
        """True when a StatusNotifierItem tray host accepted our icon."""
        return self._tray_available

    @Slot(bool)
    def setTrayAvailable(self, available: bool) -> None:
        available = bool(available)
        if self._tray_available != available:
            self._tray_available = available
            self.trayChanged.emit()

    @Property(bool, notify=stateChanged)
    def closeToTray(self) -> bool:
        """Applied (saved) close-to-tray preference."""
        return bool(getattr(self.cfg, "close_to_tray", False))

    # ==================================================================
    # Properties: child objects
    # ==================================================================
    @Property(QObject, constant=True)
    def profiles(self):
        return self.profiles_model

    @Property(QObject, constant=True)
    def historyModel(self):
        return self.history_model

    @Property(QObject, constant=True)
    def historyFilter(self):
        return self.history_filter

    @Property(QObject, constant=True)
    def recentHistory(self):
        return self.recent_history

    @Property(QObject, constant=True)
    def providers(self):
        return self._providers

    @Property(QObject, constant=True)
    def settings(self):
        return self._settings

    @Property(QObject, constant=True)
    def profileEditor(self):
        return self._profile_editor

    @Property(QObject, constant=True)
    def colors(self):
        return self._colors

    @Property(QObject, constant=True)
    def stats(self):
        return self._stats

    # ==================================================================
    # Lifecycle
    # ==================================================================
    @Slot()
    def start(self) -> None:
        # Launch paused: no capture polling until the user turns On.
        # OCR-once (F8 / button / --ocr-once) still works on demand.
        if self.headless or self.overlay is not None:
            return
        self._create_overlay()
        self._refresh_capabilities()
        self._configure_worker()
        self._apply_overlay()
        self._resume_portal()
        self._apply_network()
        self._apply_global_hotkeys()
        self._apply_profile_watch_timer()
        self.stateChanged.emit()

    @Slot()
    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._notify_capture_skipped("Capture cancelled — engine shutting down")
        self._cancel_input()
        self._cancel_onboarding_test()
        self._request_id += 1
        self._compare_id += 1
        self._cache_stats_id += 1
        self._cache_clear_id += 1
        self._cache_clearing = False
        self._tm_import_id += 1
        self._tm_export_id += 1
        self._tm_stats_id += 1
        self._plugins_request_id += 1
        self._plugins_busy = False
        self._argos_list_id += 1
        self._argos_install_id += 1
        self._argos_remove_id += 1
        self._argos_busy = False
        self._argos_operation = ""
        self._tts_speak_id += 1
        self._tts_voices_id += 1
        self._piper_list_id += 1
        self._piper_download_id += 1
        self._piper_import_id += 1
        self._piper_remove_id += 1
        self._tts_speaking = False
        self._piper_busy = False
        self._piper_operation = ""
        self._dict_status_id += 1
        self._dict_download_id += 1
        self._dict_import_id += 1
        self._dict_remove_id += 1
        self._dict_req_id += 1
        self._dict_busy = False
        self._dict_operation = ""
        self._dict_lookup_busy = False
        self._dict_lookup_error = ""
        self._dict_panel_visible = False
        self._anki_req_id += 1
        self._anki_test_req_id += 1
        self._anki_test_busy = False
        self._anki_test_ok = False
        self._anki_test_status = ""
        self._anki_send_busy = False
        self._anki_send_ok = False
        self._anki_send_status = ""
        self._overlay_quick_open = False
        try:
            self._worker.cancelAllArgos()
        except Exception:
            pass
        try:
            self._worker.cancelAllTts()
        except Exception:
            pass
        try:
            from ..tts.speak import stop as _stop_tts
            _stop_tts()
        except Exception:
            pass
        self._busy = False
        self._pending_once = False
        self._trigger_active = False
        self._trigger_seq += 1
        self._global_bind_seq += 1
        self._missed_tick = False
        self._pending_trigger = False
        self._stage = "idle"
        self._quick_translate_visible = False
        self._quick_job_id = None
        self._quick_kind = ""
        self._quick_job_path = ""
        self._quick_status = ""
        self._quick_error = ""
        self._quick_message = ""
        self._quick_src = ""
        self._quick_dst = ""
        self._quick_provider = ""
        self._quick_progress = _empty_quick_progress()
        self._timer.stop()
        self._history_save_timer.stop()
        self._profile_watch_timer.stop()
        self._cache_stats_emitter.cancel()
        _unregister_background_controller(self)
        try:
            self._stats.stop_timer()
        except Exception:
            pass
        for model in (
                self.history_model, self.history_filter, self.recent_history,
                self._providers, self._hook_threads_model, self._stats):
            cancel = getattr(model, "cancel_pending", None)
            if callable(cancel):
                try:
                    cancel()
                except Exception:
                    pass
        self._progress_changed.cancel()
        self._argos_progress_changed.cancel()
        self._piper_progress_changed.cancel()
        self._hook_poll_gen += 1
        self._hook_poll_busy = False
        self._hook_processes_token += 1
        self._hook_processes_busy = False
        self._capabilities_generation += 1
        self._bg_shutdown.set()
        self._bg_callbacks.clear()
        self._profile_autoswitch_seq += 1
        self._profile_autoswitch_busy = False
        self._profile_autoswitch_last_sig = None
        self._stop_clipboard_watch()
        try:
            if self._hook is not None:
                self._hook.stop()
        except Exception:
            pass
        try:
            if self._api is not None:
                self._api.stop()
        except Exception:
            pass
        with self._global_portal_lock:
            self._global_bind_seq += 1
            portal, self._global_portal = self._global_portal, None
            x11_backend, self._x11_hotkeys = self._x11_hotkeys, None
            self._x11_trigger_key = None
            self._global_trigger_seq = ""
        if portal is not None:
            Thread(target=_safe_portal_close, args=(portal,),
                   name="crescent-globalhotkey-close", daemon=True).start()
        if x11_backend is not None:
            try:
                x11_backend.close()
            except Exception:
                pass
        self._thread.quit()
        if not self._thread.wait(self._WORKER_SHUTDOWN_WAIT_MS):
            # The network call cannot be forcibly interrupted. Transfer
            # ownership before the controller (and its Qt children) can die.
            self._thread.setParent(None)
            Thread(target=_await_worker_exit, args=(self._thread, self._worker),
                   name="crescent-worker-shutdown", daemon=False).start()
        try:
            self.history.save()
        except Exception:
            pass
        try:
            if self.overlay is not None:
                self.overlay.close()
        except Exception:
            pass
        try:
            if self.portal is not None:
                self.portal.close()
        except Exception:
            pass
        try:
            self.cfg.save()
        except Exception:
            pass

    # ==================================================================
    # Transport / pipeline
    # ==================================================================
    def _tick(self) -> None:
        if self._hook is not None and self.hookAttached:
            try:
                self._poll_hook()
            except Exception:
                pass
        if self._use_hook_only():
            return
        if not self._running or self._busy:
            if self._running and self._busy:
                self._missed_tick = True
            return
        self._missed_tick = False
        self._dispatch(force=False)

    def _use_hook_only(self) -> bool:
        if self.inputMode in ("hook", "clipboard"):
            return True
        return bool(self.hookAttached and getattr(self.cfg, "hook_skip_ocr_when_attached", True))

    def _dispatch(self, force: bool) -> bool:
        if self._shutdown_done:
            return False
        if self._region_stale_now():
            # Wrong coordinate space for the current source: capturing would
            # read unrelated pixels (often Crescent's own window).
            if self._stage != "idle":
                self._stage = "idle"
                self.stateChanged.emit()
            return False
        if self._busy:
            if force:
                self._pending_once = True
            return False
        # Self-capture prevention: in-place overlay sits directly over the game
        # text, so monitor capture (grim/mss/monitor portal) would OCR our own
        # translated overlay unless we unmap it for one compositor frame first.
        anchor = (self._ov_str("overlay_anchor", "above") or "above").strip().lower()
        is_window_portal = self.portalPinned and self._portal_source() == "window"
        if (
            anchor == "inplace"
            and not is_window_portal
            and bool(getattr(self.cfg, "overlay_inplace_hide_on_capture", True))
            and self._overlay_visible
            and self.overlay is not None
            and (force or self._auto_mode() == "trigger")
        ):
            self._hide_overlay(silent=True)
            self._request_id += 1
            req_id = self._request_id
            self._busy = True
            self._stage = "capture"
            self.stateChanged.emit()

            def _after_hide():
                if self._shutdown_done or req_id != self._request_id:
                    return
                pf = self._portal_frame()
                self.processRequested.emit(req_id, pf, list(self._context), bool(force))

            QTimer.singleShot(25, _after_hide)
            return True
        portal_frame = self._portal_frame()
        self._request_id += 1
        self._busy = True
        self._stage = "capture"
        self.stateChanged.emit()
        self.processRequested.emit(self._request_id, portal_frame, list(self._context), bool(force))
        return True

    def _portal_frame(self):
        if self.portal is None or getattr(self.portal, "stream", None) is None:
            return None
        stream = getattr(self.portal, "stream", None)
        try:
            source_type = str(getattr(stream, "source_type", "") or "")
        except Exception:
            source_type = ""
        try:
            position = getattr(stream, "position", None)
            if position is not None:
                position = (int(position[0]), int(position[1]))
        except Exception:
            position = None
        try:
            required = bool(getattr(self.cfg, "portal_pinned_only", False))
        except Exception:
            required = False
        # Window coordinates are window-local, so a desktop fallback can
        # never be mapped back onto them. Fail closed even when the explicit
        # "pinned only" switch is off; otherwise a missed PipeWire buffer
        # silently OCRs the desktop.
        if source_type == "window":
            required = True
        try:
            frame = self.portal.frame()
        except Exception:
            frame = None
            if not required:
                return None
        # Keep returning the envelope when the buffer is missing: the worker
        # then skips the tick instead of switching sources.
        # Delivery while minimized/occluded depends on the compositor.
        return {"frame": frame, "source_type": source_type or "window",
                "position": position, "required": required}

    def _pause_portal(self) -> None:
        try:
            if self.portal is not None:
                self.portal.pause()
        except Exception:
            pass

    def _resume_portal(self) -> None:
        try:
            if self.portal is not None:
                self.portal.resume()
        except Exception:
            pass

    def _cancel_input(self) -> None:
        if self._input_cancel is not None:
            self._input_cancel.set()
            self._input_cancel = None
        if self._quick_job_id is not None:
            self._quick_job_id = None
            self._quick_progress = _empty_quick_progress("cancelled")
            self._quick_status = "" if self._shutdown_done else tr("Cancelled", 'AppController')
            self._quick_error = ""

    def _configure_worker(self) -> None:
        self._notify_capture_skipped("Capture cancelled — configuration changed")
        self._cancel_input()
        self._cancel_onboarding_test()
        # Queued results from the previous configuration must not update the
        # overlay, history or context after a save/profile/region change.
        self._request_id += 1
        self._compare_id += 1
        self._trigger_seq += 1
        self._busy = False
        self._trigger_active = False
        self._pending_once = False
        self._missed_tick = False
        self._pending_trigger = False
        self._stage = "idle"
        self._all_results = []
        try:
            self.configureRequested.emit(asdict(self.cfg), asdict(self.profile))
        except Exception:
            pass
        self.refreshCacheStats()

    def _notify_capture_skipped(self, detail: str = "") -> None:
        """Notify engine-style consumers that an in-flight capture ended without
        a translation result (worker skip, pipeline skip, or invalidation)."""
        try:
            self.captureSkipped.emit(
                str(detail or "Capture skipped before producing a result"))
        except Exception:
            pass

    def _maybe_pending(self) -> None:
        if self._busy:
            return
        request_id = self._request_id
        if self._pending_once:
            self._pending_once = False

            def dispatch_pending():
                if request_id == self._request_id:
                    self._dispatch(force=True)

            QTimer.singleShot(0, dispatch_pending)
            return
        if self._pending_hook_text is not None and self._running:
            pending_hook = self._pending_hook_text
            pending_engine = getattr(self, "_pending_hook_engine", "hook") or "hook"
            self._pending_hook_text = None
            self._pending_hook_engine = "hook"
            if pending_hook and pending_hook != self._hook_last_translated:
                def dispatch_hook():
                    if request_id == self._request_id and self._running:
                        self._hook_last_translated = pending_hook
                        self._translate_text(pending_hook, engine=pending_engine)

                QTimer.singleShot(0, dispatch_hook)
                return
        if self._pending_trigger and self._running:
            self._pending_trigger = False

            def dispatch_trigger():
                if request_id == self._request_id and self._running:
                    self._begin_trigger()

            QTimer.singleShot(0, dispatch_trigger)
            return
        if self._missed_tick and self._running and self._auto_mode() != "trigger":
            self._missed_tick = False

            def dispatch_missed():
                if request_id == self._request_id and self._running:
                    self._tick()

            QTimer.singleShot(0, dispatch_missed)

    def _store_capture_preview(self, png: bytes, width: int, height: int) -> None:
        """Store raw capture bytes + dimensions; QImage decodes lazily."""
        if not png:
            return
        emit_capture = False
        with self._capture_lock:
            if self._current_page == 1 or not self._running:
                self._pending_capture = None
                self._last_capture_png = png
                self._capture_w = int(width or 0)
                self._capture_h = int(height or 0)
                self._capture_image = None
                self._capture_image_rev = -1
                self._capture_revision += 1
                emit_capture = True
            else:
                self._pending_capture = (png, int(width or 0), int(height or 0))
        if emit_capture:
            self.captureImageChanged.emit()

    @Slot(int, str)
    def _on_stage(self, request_id: int, stage: str) -> None:
        if (self._shutdown_done or self._input_cancel is not None
                or request_id != self._request_id):
            return
        if stage == "idle" and self._trigger_active:
            stage = "settling"
        if stage != self._stage:
            self._stage = stage
            self.stateChanged.emit()

    @Slot(int, object)
    def _on_result(self, request_id: int, result) -> None:
        if request_id != self._request_id:
            return
        self._busy = False
        self._stage = "idle"
        # A completed capture ends any trigger burst; the next one starts
        # from a fresh settle wait (Luna's trigger + wait-for-stable).
        self._trigger_active = False
        # Always store raw capture bytes + dimensions cheaply and decode
        # QImage lazily inside capture_image(). Only bump lastCaptureRevision
        # while the Profiles preview is visible (or paused) so Live doesn't
        # pay QML image reloads; entering page 1 flushes pending frames.
        if getattr(result, "png", b""):
            self._store_capture_preview(
                result.png,
                int(getattr(result, "capture_width", 0) or 0),
                int(getattr(result, "capture_height", 0) or 0))
        if getattr(result, "skipped", False):
            self._last_partial_errors = []
            self._notify_capture_skipped("Capture skipped — no text detected")
            self.stateChanged.emit()
            self._maybe_pending()
            return
        if getattr(result, "error", ""):
            self._last_partial_errors = []
            self._set_error(result.error)
            self._stats.record_failure()
            self._overlay_error(getattr(result, "src", ""), result.error)
            self.errorRaised.emit("Translation failed", result.error)
            self.stateChanged.emit()
            self._maybe_pending()
            return

        partial_errors = [
            str(err) for err in (getattr(result, "partial_errors", None) or [])
            if str(err)
        ]
        self._last_conf = float(result.confidence or 0.0)
        self._last_latency = int(result.timings.get("total", 0))
        self._stats.record_result(result.timings, self._last_conf)
        if partial_errors:
            # Keep the valid read/time sample but surface a failure count too.
            self._stats.record_failure()
        self._capture_backend = result.capture_backend or self._capture_backend
        self._ocr_engine = result.ocr_engine or self._ocr_engine
        self._ocr_boxes = []
        for b in (result.boxes or []):
            try:
                # Engines disagree on shape: tuples/lists of 4 numbers, or
                # dicts with x/y/w/h keys. A single malformed box must not
                # abort the whole result.
                if isinstance(b, dict):
                    x, y, w, h = (float(b[k]) for k in ("x", "y", "w", "h"))
                elif len(b) == 4:
                    x, y, w, h = (float(v) for v in b)
                else:
                    continue
                self._ocr_boxes.append(
                    {"x": x, "y": y, "w": w, "h": h,
                     "text": result.src[:80], "score": self._last_conf})
            except (TypeError, ValueError, KeyError):
                continue
        res_blocks = getattr(result, "blocks", None) or []
        eff_anchor = (self._ov_str("overlay_anchor", "above") or "above").strip().lower()

        def _overlay_capture_result() -> None:
            if eff_anchor == "inplace" and res_blocks:
                rx, ry, _rw, _rh = self.profile.region.as_tuple()
                window_local = bool(getattr(self.profile, "region_window_local", False))
                ox = 0.0 if window_local else float(rx)
                oy = 0.0 if window_local else float(ry)
                screen_blocks = [
                    {**b, "x": float(b.get("x", 0.0)) + ox,
                     "y": float(b.get("y", 0.0)) + oy}
                    for b in res_blocks
                    if isinstance(b, dict)
                ]
                self._overlay_blocks(
                    result.src, result.dst, screen_blocks, result.provider)
            else:
                self._overlay_text(result.src, result.dst, result.provider)

        self._publish_translation(
            result.src, result.dst, result.provider,
            engine=result.ocr_engine,
            src_lang=getattr(result, "detected_lang", "") or "",
            confidence=self._last_conf,
            latency_ms=self._last_latency,
            overlay_fn=_overlay_capture_result,
            reused=bool(getattr(result, "reused", False)),
            partial_errors=partial_errors)
        self._update_overlay_overlap()
        # Disk/cache stats are diagnostics, not hot-path work: coalesce the
        # worker refresh after bursts of results.
        self._schedule_cache_stats_refresh()
        self._maybe_pending()

    @Slot(int, str)
    def _on_failed(self, request_id: int, message: str) -> None:
        if request_id != self._request_id:
            return
        self._last_partial_errors = []
        self._busy = False
        self._trigger_active = False
        self._stage = "idle"
        self._set_error(message)
        self._stats.record_failure()
        self._overlay_error("", message)
        self.errorRaised.emit("Pipeline error", message)
        self.stateChanged.emit()
        self._maybe_pending()

    @Slot(int)
    def _on_skipped(self, request_id: int) -> None:
        if request_id != self._request_id:
            return
        self._last_partial_errors = []
        self._busy = False
        self._stage = "settling" if self._trigger_active else "idle"
        # Trigger mode: an unsettled poll — keep sampling at the fast tick
        # until the frame stops changing (Luna's wait-for-stable).
        if self._trigger_active:
            seq = self._trigger_seq
            QTimer.singleShot(
                self.cfg.fast_tick_for(self.profile),
                lambda s=seq: self._trigger_poll(s),
            )
        else:
            # Terminal skip: notify engine-style consumers waiting on this
            # capture. Intermediate trigger settling polls keep polling.
            self._notify_capture_skipped(
                "Capture skipped — no new frame or region not ready")
        self.stateChanged.emit()
        self._maybe_pending()

    def _collect_provider_secret_values(self) -> list[str]:
        secrets: list[str] = []

        def collect(value, *, secret: bool = False) -> None:
            if isinstance(value, str):
                if secret and value:
                    secrets.append(value)
                return
            if isinstance(value, dict):
                for key, item in value.items():
                    collect(item, secret=secret or _is_provider_secret_key(key))
            elif isinstance(value, (list, tuple)):
                for item in value:
                    collect(item, secret=secret)

        try:
            values = dict(self._settings.values or {})
        except Exception:
            values = {}
        for field_name in _SECRET_FIELDS:
            value = values.get(field_name)
            if value:
                secrets.append(str(value))
        raw_providers = values.get("providers") or []
        if isinstance(raw_providers, list):
            for item in raw_providers:
                if not isinstance(item, dict):
                    continue
                keys = item.get("keys") or []
                if isinstance(keys, str):
                    keys = [keys]
                for key in keys if isinstance(keys, (list, tuple)) else []:
                    if key:
                        secrets.append(str(key))
                collect(item.get("options") or {})
                collect(item.get("extra") or {})

        provider_groups = []
        try:
            provider_groups.append(list(self._settings.effectiveProviders()))
        except Exception:
            pass
        try:
            provider_groups.append(list(self.cfg.effective_providers()))
        except Exception:
            pass
        for group in provider_groups:
            for provider in group:
                secrets.extend(str(k) for k in (provider.keys or []) if str(k))
                collect(provider.options or {})
                collect(provider.extra or {})
        for field_name in _SECRET_FIELDS:
            value = str(getattr(self.cfg, field_name, "") or "")
            if value:
                secrets.append(value)
        return secrets

    def _redact_provider_secrets(self, text, extra_secrets=None) -> str:
        result = str(text or "")
        if not result:
            return result
        secrets = list(self._collect_provider_secret_values())
        if extra_secrets:
            secrets.extend(str(s) for s in extra_secrets if str(s))
        for secret in sorted(set(secrets), key=len, reverse=True):
            if secret and secret in result:
                result = result.replace(secret, "***")
        return result

    # -- Opt-in translator plugins -----------------------------------------
    def _draft_enabled_plugins(self) -> list[str]:
        try:
            raw = self._settings.values.get("enabled_plugins", [])
        except Exception:
            raw = getattr(self.cfg, "enabled_plugins", [])
        return _normalize_enabled_plugin_ids(raw)

    def _sanitize_plugin_entry(self, item: dict) -> dict:
        def clean(value, limit: int = 300) -> str:
            return self._redact_provider_secrets(str(value or ""))[:limit]

        providers: list[dict] = []
        raw_providers = item.get("providers")
        if isinstance(raw_providers, list):
            for provider in raw_providers[:50]:
                if not isinstance(provider, dict):
                    continue
                providers.append({
                    "id": clean(provider.get("id", ""), 80),
                    "providerType": clean(provider.get("providerType", ""), 160),
                    "name": clean(provider.get("name", ""), 120),
                    "description": clean(provider.get("description", ""), 300),
                })
        try:
            translator_count = int(item.get("translatorCount") or len(providers))
        except (TypeError, ValueError):
            translator_count = len(providers)
        status = clean(item.get("status", "error"), 20)
        return {
            "id": clean(item.get("id", ""), 80),
            "name": clean(item.get("name") or item.get("id") or "", 120),
            "version": clean(item.get("version", ""), 40),
            "description": clean(item.get("description", ""), 300),
            "path": clean(item.get("path", ""), 300),
            "enabled": bool(item.get("enabled")),
            "status": status,
            "loaded": bool(item.get("loaded")),
            "error": clean(item.get("error", ""), 400),
            "providers": providers,
            "translatorCount": max(0, translator_count),
        }

    @Slot()
    def refreshPlugins(self) -> None:
        """Ask the worker thread to rescan/validate plugins in the draft."""
        if self._shutdown_done:
            return
        self._plugins_request_id += 1
        self._plugins_busy = True
        self.pluginsChanged.emit()
        try:
            self.pluginsListRequested.emit(
                self._plugins_request_id, self._draft_enabled_plugins())
        except Exception:
            self._plugins_busy = False
            self.pluginsChanged.emit()

    @Slot(str, bool)
    def setPluginEnabled(self, plugin_id: str, enabled: bool) -> None:
        """Toggle an opt-in plugin in the settings draft and refresh listing."""
        if self._shutdown_done:
            return
        pid = str(plugin_id or "").strip()
        if not pid:
            return
        current = self._draft_enabled_plugins()
        if enabled:
            if pid not in current:
                current.append(pid)
        else:
            current = [item for item in current if item != pid]
        self._settings.setValue("enabled_plugins", current)
        updated: list[dict] = []
        for entry in self._plugins_entries:
            item = dict(entry)
            item["providers"] = [dict(p) for p in (entry.get("providers") or [])]
            if item.get("id") == pid and not enabled:
                item["enabled"] = False
                item["loaded"] = False
                item["status"] = "disabled"
                item["error"] = ""
                item["providers"] = []
                item["translatorCount"] = 0
            elif item.get("id") == pid:
                item["enabled"] = True
            updated.append(item)
        self._plugins_entries = updated
        self._diagnostics_report = self._build_report()
        self.pluginsChanged.emit()
        self.stateChanged.emit()
        self.refreshPlugins()

    @Slot(int, object)
    def _on_plugins_list(self, request_id: int, snapshot) -> None:
        if self._shutdown_done or request_id != self._plugins_request_id:
            return
        self._plugins_busy = False
        if isinstance(snapshot, dict):
            directory = str(snapshot.get("directory") or "")
            if directory:
                self._plugins_directory = directory
            raw_entries = snapshot.get("plugins")
            entries = []
            if isinstance(raw_entries, list):
                for item in raw_entries[:100]:
                    if isinstance(item, dict):
                        entries.append(self._sanitize_plugin_entry(item))
            self._plugins_entries = entries
            raw_diag = snapshot.get("diagnostics")
            if isinstance(raw_diag, list):
                self._plugins_diagnostics = [
                    self._redact_provider_secrets(str(item))[:400]
                    for item in raw_diag[:30]
                ]
            else:
                self._plugins_diagnostics = []
        self._update_plugin_capability()
        self._diagnostics_report = self._build_report()
        self.pluginsChanged.emit()
        self.stateChanged.emit()

    def _plugin_capability_entry(self) -> dict:
        entries = self._plugins_entries
        loaded = [e for e in entries
                  if e.get("loaded") and e.get("status") == "ready"]
        errors = [e for e in entries
                  if e.get("status") == "error" and e.get("error")]
        enabled_count = len(self._draft_enabled_plugins())
        if entries:
            detail = (f"{len(loaded)} loaded · {enabled_count} enabled · "
                      f"{len(entries)} installed")
        else:
            detail = "No plugins installed"
        if errors:
            hint = (f"{len(errors)} plugin error(s) — see Translator plugins "
                    "in Settings → Translation")
        elif not entries:
            hint = "Opt-in Python translator plugins live in the config plugins folder"
        else:
            hint = ""
        return {
            "name": "Translator plugins",
            "ok": not errors,
            "tier": "optional",
            "detail": detail,
            "hint": hint,
        }

    def _update_plugin_capability(self) -> None:
        entry = self._plugin_capability_entry()
        for index, cap in enumerate(self._capabilities):
            if isinstance(cap, dict) and cap.get("name") == "Translator plugins":
                self._capabilities[index] = entry
                return
        self._capabilities.append(entry)

    def _tm_capability_entry(self) -> dict:
        try:
            stats = self.translation_memory.stats()
        except Exception as exc:
            stats = {"entries": 0, "lookups": 0, "load_error": str(exc)[:160]}
        entries = int(stats.get("entries", stats.get("count", 0)) or 0)
        lookups = int(stats.get("lookups", 0) or 0)
        load_error = str(stats.get("load_error", "") or "")
        detail = f"{entries} entr{'y' if entries == 1 else 'ies'}"
        if lookups:
            hits = int(stats.get("hits", 0) or 0)
            detail += f" · {hits}/{lookups} hits"
        return {
            "name": "Translation memory",
            "ok": not bool(load_error),
            "tier": "core",
            "detail": detail,
            "hint": (f"Store unreadable: {load_error}" if load_error
                     else "Editable overrides checked before providers and cache"),
            "stats": stats,
        }

    def _update_tm_capability(self) -> None:
        entry = self._tm_capability_entry()
        for index, cap in enumerate(self._capabilities):
            if isinstance(cap, dict) and cap.get("name") == "Translation memory":
                self._capabilities[index] = entry
                return
        self._capabilities.append(entry)

    def _refresh_dict_status_sync(self) -> None:
        try:
            from ..dict import service as dict_service
            path = str(getattr(self.cfg, "dict_jmdict_path", "") or "") or None
            snap = dict_service.diagnostics(jmdict_path=path)
            if isinstance(snap, dict):
                self._dict_status = snap
        except Exception as exc:
            self._dict_status = {
                "source": self.dictSource,
                "jmdict": {"available": False, "entries": None,
                           "error": str(exc)},
                "yomitan": {"count": 0, "dictionaries": []},
                "tokenizer": {"available": False, "error": str(exc),
                              "hint": ""},
            }

    def _dict_capability_entries(self) -> list[dict]:
        try:
            from ..dict import service as dict_service
            return list(dict_service.capabilities_from_status(
                self._dict_status or {}))
        except Exception:
            return []

    def _provider_name_exists(self, name: str) -> bool:
        nl = str(name or "").strip().lower()
        return any(str(n).lower() == nl for n in self._providers.names)

    def _provider_type_for_name(self, name: str) -> str:
        nl = str(name or "").strip().lower()
        for i, row_name in enumerate(self._providers.names):
            if str(row_name).lower() == nl:
                instance = self._providers.instanceAt(i)
                if instance is not None:
                    return str(instance.type or "").strip().lower()
        for getter in (self._settings.effectiveProviders,
                       self.cfg.effective_providers):
            try:
                providers = getter()
            except Exception:
                continue
            for provider in providers:
                if str(provider.name).lower() == nl:
                    return str(provider.type or "").strip().lower()
        return ""

    def _is_ollama_provider_name(self, name: str) -> bool:
        ptype = self._provider_type_for_name(name)
        if ptype:
            return ptype in _PROVIDER_OLLAMA_TYPES or ptype.startswith("ollama:")
        nl = str(name or "").strip().lower()
        return (nl == "ollama" or nl.startswith("ollama:")
                or nl in ("ollama-generic", "ollama-milmmt", "milmmt",
                          "ollama-translategemma", "translategemma"))

    def _cancel_provider_test_snapshots(self, name: str) -> None:
        nl = str(name or "").strip().lower()
        for entry in self._provider_test_snapshots.get(nl, []):
            entry["canceled"] = True
        self._provider_test_results.pop(nl, None)

    @Slot(str, bool, str)
    def _on_provider_status(self, name: str, ok: bool, detail: str) -> None:
        nl = (name or "").strip().lower()
        snapshot = None
        pending = self._provider_test_snapshots.get(nl)
        if pending:
            snapshot = pending.pop(0)
            if not pending:
                self._provider_test_snapshots.pop(nl, None)
        if snapshot is not None:
            if snapshot.get("canceled"):
                return
            if snapshot.get("row_existed") and not self._provider_name_exists(name):
                self._provider_test_results.pop(nl, None)
                return
        extra = snapshot.get("secrets") if snapshot is not None else None
        detail = self._redact_provider_secrets(detail, extra_secrets=extra)
        self._providers.setStatus(name, "ok" if ok else "down", detail)
        self._provider_test_results[nl] = {
            "status": "ok" if ok else "down",
            "detail": detail,
        }
        if self._is_ollama_provider_name(name):
            self._ollama_status = "ready" if ok else detail
        self._diagnostics_report = self._build_report()
        label = {
            "google": "Google",
            "deepl": "DeepL",
            "openai-compat": "LLM",
            "libre": "LibreTranslate",
            "lingva": "Lingva",
            "ollama": "Ollama",
            "bing": "Bing",
            "mymemory": "MyMemory",
        }.get(nl, name)
        self.toastRequested.emit(
            f"{label}: {detail}" if ok
            else tr("{label} test failed: {detail}", "AppController").format(
                label=label, detail=detail)
        )
        self.providersChanged.emit()
        self.stateChanged.emit()

    @Slot(list)
    def _on_ollama_models(self, models) -> None:
        self._ollama_models = [str(m) for m in (models or [])]
        self.ollamaModelsChanged.emit()

    @Slot(int, object)
    def _on_cache_stats(self, request_id: int, stats) -> None:
        if self._shutdown_done or request_id != self._cache_stats_id:
            return
        if isinstance(stats, dict):
            self._cache_stats = dict(stats)
        self._diagnostics_report = self._build_report()
        self.cacheChanged.emit()

    @Slot(int, bool, str, object)
    def _on_cache_cleared(self, request_id: int, ok: bool,
                          message: str, stats) -> None:
        if self._shutdown_done or request_id != self._cache_clear_id:
            return
        if isinstance(stats, dict):
            self._cache_stats = dict(stats)
        self._cache_clearing = False
        self._diagnostics_report = self._build_report()
        self.cacheChanged.emit()
        self.toastRequested.emit(str(message or (tr("Cache cleared", 'AppController') if ok else tr("Cache clear failed", 'AppController'))))

    # -- Argos offline model manager ---------------------------------------
    def _apply_argos_snapshot(self, snapshot) -> None:
        if not isinstance(snapshot, dict) or snapshot.get("busy"):
            return
        if "available" in snapshot:
            self._argos_available = bool(snapshot.get("available"))
        status = str(snapshot.get("status") or "")
        if status:
            self._argos_status = status
        if isinstance(snapshot.get("installed_pairs"), list):
            self._argos_installed_pairs = [
                dict(pair) if isinstance(pair, dict) else pair
                for pair in snapshot.get("installed_pairs") or []
            ]
        if isinstance(snapshot.get("installed_packages"), list):
            self._argos_installed_packages = [
                dict(pkg) if isinstance(pkg, dict) else pkg
                for pkg in snapshot.get("installed_packages") or []
            ]
        error = str(snapshot.get("error") or "")
        if error:
            self._argos_error = error
        elif not self._argos_busy and status != "missing":
            self._argos_error = ""

    @Slot(int, object)
    def _on_argos_list(self, request_id: int, snapshot) -> None:
        if self._shutdown_done or request_id != self._argos_list_id:
            return
        if isinstance(snapshot, dict) and snapshot.get("busy"):
            self._argos_error = str(
                snapshot.get("error") or tr("Another Argos model operation is already running", 'AppController'))
        else:
            self._apply_argos_snapshot(snapshot)
        self._diagnostics_report = self._build_report()
        self.argosChanged.emit()

    @Slot(int, float, str)
    def _on_argos_progress(self, request_id: int, fraction: float,
                           message: str) -> None:
        if self._shutdown_done or not self._argos_busy:
            return
        expected = (self._argos_install_id if self._argos_operation == "install"
                    else self._argos_remove_id if self._argos_operation == "remove"
                    else -1)
        if request_id != expected:
            return
        try:
            self._argos_progress = max(0.0, min(1.0, float(fraction)))
        except (TypeError, ValueError):
            pass
        self._argos_stage = str(message or "")
        self._argos_progress_changed.schedule()

    def _finish_argos_operation(self, request_id: int, expected_id: int,
                                kind: str, ok: bool, message: str,
                                snapshot) -> None:
        if self._shutdown_done or request_id != expected_id:
            return
        self._argos_progress_changed.cancel()
        self._argos_busy = False
        self._argos_operation = ""
        self._argos_stage = str(message or "")
        if ok:
            self._argos_progress = 1.0
        self._apply_argos_snapshot(snapshot)
        if ok:
            if self._argos_error and not isinstance(snapshot, dict):
                self._argos_error = ""
            if isinstance(snapshot, dict) and not snapshot.get("error"):
                self._argos_error = ""
        else:
            if isinstance(snapshot, dict) and snapshot.get("busy"):
                self._argos_error = str(message or self._argos_error)
            else:
                self._argos_error = str(
                    message or (tr("Argos model operation failed", 'AppController')))
        self._diagnostics_report = self._build_report()
        self.argosChanged.emit()
        if kind == "install":
            fallback = (tr("Argos install failed", "AppController") if not ok
                        else tr("Argos package installed", "AppController"))
        else:
            fallback = (tr("Argos remove failed", "AppController") if not ok
                        else tr("Argos package removed", "AppController"))
        self.toastRequested.emit(str(message or fallback))

    @Slot(int, bool, str, object)
    def _on_argos_install_ready(self, request_id: int, ok: bool,
                                message: str, snapshot) -> None:
        self._finish_argos_operation(
            request_id, self._argos_install_id, "install", ok, message, snapshot)

    @Slot(int, bool, str, object)
    def _on_argos_remove_ready(self, request_id: int, ok: bool,
                               message: str, snapshot) -> None:
        self._finish_argos_operation(
            request_id, self._argos_remove_id, "remove", ok, message, snapshot)

    # -- TTS / Piper voice manager handlers -------------------------------
    @Slot(int, object)
    def _on_tts_voices(self, request_id: int, snapshot) -> None:
        if self._shutdown_done or request_id != self._tts_voices_id:
            return
        if isinstance(snapshot, dict):
            raw_voices = snapshot.get("voices")
            if isinstance(raw_voices, list):
                cleaned: list[dict] = []
                for entry in raw_voices:
                    if isinstance(entry, dict):
                        cleaned.append(dict(entry))
                    elif entry is not None:
                        text = str(entry)
                        cleaned.append({
                            "id": text, "name": text, "engine": "",
                            "language": "", "path": "", "metadata": {},
                        })
                self._tts_voices = cleaned
            engines = snapshot.get("engines")
            if isinstance(engines, list):
                self._tts_engines = [str(e) for e in engines]
            available = snapshot.get("available_engines")
            if isinstance(available, list):
                self._tts_available_engines = [str(e) for e in available]
            optional = snapshot.get("optional")
            if isinstance(optional, dict):
                self._tts_optional = dict(optional)
            error = str(snapshot.get("error") or "")
            if error:
                self._tts_error = error
        elif isinstance(snapshot, list):
            self._tts_voices = [
                dict(v) if isinstance(v, dict) else {
                    "id": str(v), "name": str(v), "engine": "",
                    "language": "", "path": "", "metadata": {},
                } for v in snapshot
            ]
        self._diagnostics_report = self._build_report()
        self.ttsChanged.emit()

    @Slot(int, bool, str, str)
    def _on_tts_speak_ready(self, request_id: int, ok: bool,
                            engine: str, error: str) -> None:
        if self._shutdown_done or request_id != self._tts_speak_id:
            return
        self._tts_speaking = False
        self._tts_error = "" if ok else str(error or tr("Speech failed", 'AppController'))
        self.ttsChanged.emit()
        if not ok:
            self.toastRequested.emit(tr('Speech failed: {arg0}', 'AppController').format(arg0=(self._tts_error)))

    def _apply_piper_snapshot(self, snapshot) -> None:
        if not isinstance(snapshot, dict) or snapshot.get("busy"):
            return
        if "available" in snapshot:
            self._piper_available = bool(snapshot.get("available"))
        if isinstance(snapshot.get("voices"), list):
            self._piper_voices = [
                dict(v) if isinstance(v, dict) else v
                for v in snapshot.get("voices") or []
            ]
        elif isinstance(snapshot.get("installed_voices"), list):
            self._piper_voices = [
                dict(v) if isinstance(v, dict) else v
                for v in snapshot.get("installed_voices") or []
            ]
        if snapshot.get("managed_dir"):
            self._piper_managed_dir = str(snapshot.get("managed_dir"))
        if snapshot.get("cache_dir"):
            self._piper_cache_dir = str(snapshot.get("cache_dir"))
        if snapshot.get("base_url"):
            self._piper_base_url = str(snapshot.get("base_url"))
        status = str(snapshot.get("status") or "")
        if status:
            self._piper_status = status
        error = str(snapshot.get("error") or "")
        if error:
            self._piper_error = error
        elif not self._piper_busy and status != "missing":
            self._piper_error = ""

    @Slot(int, object)
    def _on_piper_list(self, request_id: int, snapshot) -> None:
        if self._shutdown_done or request_id != self._piper_list_id:
            return
        if isinstance(snapshot, dict) and snapshot.get("busy"):
            self._piper_error = str(
                snapshot.get("error")
                or tr("Another Piper voice operation is already running", 'AppController'))
        else:
            self._apply_piper_snapshot(snapshot)
        self._diagnostics_report = self._build_report()
        self.piperChanged.emit()

    @Slot(int, float, str)
    def _on_piper_progress(self, request_id: int, fraction: float,
                           message: str) -> None:
        if self._shutdown_done or not self._piper_busy:
            return
        expected = (
            self._piper_download_id if self._piper_operation == "download"
            else self._piper_import_id if self._piper_operation == "import"
            else self._piper_remove_id if self._piper_operation == "remove"
            else -1
        )
        if request_id != expected:
            return
        try:
            self._piper_progress = max(0.0, min(1.0, float(fraction)))
        except (TypeError, ValueError):
            pass
        self._piper_stage = str(message or "")
        self._piper_progress_changed.schedule()

    def _finish_piper_operation(self, request_id: int, expected_id: int,
                                kind: str, ok: bool, message: str,
                                snapshot) -> None:
        if self._shutdown_done or request_id != expected_id:
            return
        self._piper_progress_changed.cancel()
        self._piper_busy = False
        self._piper_operation = ""
        self._piper_stage = str(message or "")
        if ok:
            self._piper_progress = 1.0
        self._apply_piper_snapshot(snapshot)
        if ok:
            if not isinstance(snapshot, dict) or not snapshot.get("error"):
                self._piper_error = ""
        else:
            self._piper_error = str(message or tr("Piper voice operation failed", 'AppController'))
        if ok and isinstance(snapshot, dict) and isinstance(
                snapshot.get("voices"), list):
            piper_entries = [
                dict(v) for v in snapshot.get("voices") if isinstance(v, dict)]
            other = [
                v for v in self._tts_voices
                if not (isinstance(v, dict) and v.get("engine") == "piper")
            ]
            self._tts_voices = other + piper_entries
        self._diagnostics_report = self._build_report()
        self.piperChanged.emit()
        if ok:
            self.ttsChanged.emit()
        fallbacks = {
            "download": (tr("Piper voice download failed", "AppController"),
                         tr("Piper voice downloaded", "AppController")),
            "import": (tr("Piper voice import failed", "AppController"),
                       tr("Piper voice imported", "AppController")),
            "remove": (tr("Piper voice remove failed", "AppController"),
                       tr("Piper voice removed", "AppController")),
        }
        fail_msg, ok_msg = fallbacks.get(
            kind, (tr("Piper operation failed", "AppController"),
                   tr("Done", "AppController")))
        self.toastRequested.emit(str(message or (ok_msg if ok else fail_msg)))

    @Slot(int, bool, str, object)
    def _on_piper_download_ready(self, request_id: int, ok: bool,
                                 message: str, snapshot) -> None:
        self._finish_piper_operation(
            request_id, self._piper_download_id, "download",
            ok, message, snapshot)

    @Slot(int, bool, str, object)
    def _on_piper_import_ready(self, request_id: int, ok: bool,
                               message: str, snapshot) -> None:
        self._finish_piper_operation(
            request_id, self._piper_import_id, "import",
            ok, message, snapshot)

    @Slot(int, bool, str, object)
    def _on_piper_remove_ready(self, request_id: int, ok: bool,
                               message: str, snapshot) -> None:
        self._finish_piper_operation(
            request_id, self._piper_remove_id, "remove",
            ok, message, snapshot)

    @Slot(str, bool, int, str)
    def _on_self_test(self, stage: str, ok: bool, ms: int, detail: str) -> None:
        skipped = str(detail or "").startswith("__skipped__")
        clean_detail = detail[len("__skipped__"):] if skipped else detail
        self._self_test[stage] = {
            "ok": ok,
            "skipped": skipped,
            "ms": ms,
            "detail": clean_detail,
        }
        if stage in ("pipeline", "translate"):
            self._self_test_running = False
        self._diagnostics_report = self._build_report()
        self.selfTestStage.emit(stage, ok, ms, clean_detail)
        self.stateChanged.emit()

    def _schedule_cache_stats_refresh(self) -> None:
        if self._shutdown_done:
            return
        self._cache_stats_emitter.schedule()

    @Slot(int, object)
    def _on_compare(self, request_id: int, rows) -> None:
        if request_id != self._compare_id or request_id != self._request_id:
            return
        self._busy = False
        self._trigger_active = False
        self._stage = "idle"
        try:
            self._all_results = [{"provider": str(r.get("provider", "")),
                                  "text": str(r.get("text", ""))}
                                 for r in (rows or [])]
        except Exception:
            self._all_results = []
        self.toastRequested.emit(
            tr('Compared {arg0} engines', 'AppController').format(arg0=(len(self._all_results))) if self._all_results
            else tr("All engines failed — see Diagnostics", 'AppController'))
        self.stateChanged.emit()
        self._maybe_pending()

    # ==================================================================
    # Commands
    # ==================================================================
    @Slot()
    def pause(self) -> None:
        self._notify_capture_skipped("Capture cancelled — paused")
        if not self._running and not self._busy:
            # Even a paused pipeline can have an in-flight Anki test/send or
            # dictionary lookup; invalidate its request id so the late result
            # is dropped.
            self._anki_req_id += 1
            self._anki_test_req_id += 1
            self._dict_req_id += 1
            changed = False
            if self._anki_test_busy or self._anki_test_status:
                self._anki_test_busy = False
                self._anki_test_ok = False
                self._anki_test_status = ""
                changed = True
            if self._anki_send_busy or self._anki_send_status:
                self._anki_send_busy = False
                self._anki_send_ok = False
                self._anki_send_status = ""
                changed = True
            if self._dict_lookup_busy or self._dict_lookup_error:
                self._dict_lookup_busy = False
                self._dict_lookup_error = ""
                changed = True
            if changed:
                self.stateChanged.emit()
            return
        self._running = False
        self._trigger_active = False
        self._trigger_seq += 1
        self._cancel_input()
        self._compare_id += 1
        self._dict_req_id += 1
        self._anki_req_id += 1
        self._anki_test_req_id += 1
        self._anki_test_busy = False
        self._anki_test_ok = False
        self._anki_test_status = ""
        self._anki_send_busy = False
        self._anki_send_ok = False
        self._anki_send_status = ""
        self._dict_lookup_busy = False
        self._dict_lookup_error = ""
        # Drop any in-flight capture: its result must not pop the
        # overlay back on after pausing.
        self._request_id += 1
        self._busy = False
        self._pending_once = False
        self._missed_tick = False
        self._pending_trigger = False
        self._pending_hook_text = None
        self._hook_last_translated = ""
        self._stage = "idle"
        self._timer.stop()
        self._progress_changed.cancel()
        self._stop_clipboard_watch()
        self._stats.reset_session()
        self._pause_portal()
        self._hide_overlay()
        self._clear_live_display()
        self._apply_overlay()
        self.stateChanged.emit()

    def _clear_capture_preview(self) -> None:
        with self._capture_lock:
            self._last_capture_png = b""
            self._pending_capture = None
            self._capture_image = None
            self._capture_image_rev = -1
            self._capture_w = 0
            self._capture_h = 0
            self._ocr_boxes = []
            self._capture_revision += 1
        try:
            self.captureImageChanged.emit()
        except Exception:
            pass

    def _clear_live_display(self) -> None:
        """Paused means off: drop the Live card, boxes and session list.

        Full history (History page, autosave files) is untouched — only the
        current-session display state is reset. Translator context and the
        pipeline similarity gate are kept so resume() continues smoothly.
        """
        self._last_src = ""
        self._last_dst = ""
        self._last_provider = ""
        self._last_src_lang = ""
        self._last_conf = 0.0
        self._last_latency = 0
        self._last_partial_errors = []
        self._all_results = []
        self._dict_results = []
        self._dict_query = ""
        self._dict_lookup_busy = False
        self._dict_lookup_error = ""
        self._error_text = ""
        self._clear_capture_preview()
        try:
            self.recent_history.resetSession()
        except Exception:
            pass

    def _auto_mode(self) -> str:
        try:
            return self.cfg.auto_mode_for(self.profile)
        except Exception:
            return "period"

    def _poll_interval(self) -> int:
        """Timer interval for the active OCR trigger mode.

        analysis polls fast and lets the worker's FrameGate decide when a
        frame is settled/changed. A pinned portal buffer polls at fast_tick_ms
        (default 200 ms); unpinned desktop capture (stdout-streaming grim/mss)
        caps the floor at 250 ms unless interval_ms is even smaller. trigger
        mode does not poll at all — bursts run on the fast tick after each
        trigger.
        """
        try:
            if self._auto_mode() == "analysis":
                fast = self.cfg.fast_tick_for(self.profile)
                if self.portalPinned:
                    return fast
                return min(self.cfg.interval_for(self.profile), max(250, fast))
        except Exception:
            pass
        return self.cfg.interval_for(self.profile)

    def _sync_poll_interval(self) -> None:
        try:
            if self._running and self._use_hook_only():
                if self._hook is not None and getattr(self._hook.backend, "name", "") == "procmem":
                    self._timer.setInterval(self.cfg.fast_tick_for(self.profile))
                    self._timer.setSingleShot(False)
                    if not self._timer.isActive():
                        self._timer.start(self.cfg.fast_tick_for(self.profile))
                else:
                    self._timer.stop()
                return
            self._timer.setInterval(self._poll_interval())
            self._timer.setSingleShot(False)
            if self._running:
                if self._auto_mode() == "trigger":
                    self._timer.stop()
                elif not self._timer.isActive():
                    self._timer.start(self._poll_interval())
        except Exception:
            pass

    def _sync_hook_settings(self) -> None:
        if self._hook is None:
            return
        try:
            self._hook.set_flush_ms(self.cfg.hook_flush_ms_for(self.profile))
            if getattr(self.cfg, "hook_auto_reselect", True):
                self._hook.set_saved_signatures(
                    getattr(self.profile, "hook_selected_threads", None) or [])
            self._sync_hook_threads()
        except Exception:
            pass

    @Slot()
    def resume(self) -> None:
        if self._running:
            return
        hook_only = self._use_hook_only()
        if not hook_only and self._region_stale_now():
            self.toastRequested.emit(
                tr("Region does not match the capture source — pick it again", 'AppController'))
            return
        self._running = True
        self._stats.set_running(True)
        self._pending_hook_text = None
        self._hook_last_translated = ""
        if hook_only:
            self._apply_overlay()
            if self.inputMode == "clipboard":
                self._start_clipboard_watch()
            # ProcMemBackend still needs periodic polling when used in hook mode.
            elif self._hook is not None and getattr(self._hook.backend, "name", "") == "procmem":
                self._timer.start(self.cfg.fast_tick_for(self.profile))
            self.stateChanged.emit()
            return
        # A fresh start must OCR the current frame even when it is identical
        # to the one paused on: the worker's frame gate otherwise treats it
        # as "already translated" forever.
        self.resetStateRequested.emit()
        self._resume_portal()
        if self._auto_mode() != "trigger":
            # Trigger mode never runs the interval timer; it translates on
            # demand once a trigger burst settles (Luna parity).
            self._timer.start(self._poll_interval())
        self._apply_overlay()
        self.stateChanged.emit()
        req_id = self._request_id
        QTimer.singleShot(0, lambda r=req_id: self._resume_tick(0, r))

    def _resume_tick(self, attempt: int = 0, req_id: int | None = None) -> None:
        if not self._running or self._shutdown_done:
            return
        if req_id is not None and req_id != self._request_id:
            return
        # A portal paused by pause() needs a moment to deliver its first
        # buffer. Prefer waiting over silently capturing the desktop.
        frame = self._portal_frame()
        if (self.portalPinned and
                (frame is None or (isinstance(frame, dict)
                                   and frame.get("frame") is None)) and
                attempt < 6):
            cur = self._request_id if req_id is None else req_id
            QTimer.singleShot(70, lambda a=attempt + 1, r=cur: self._resume_tick(a, r))
            return
        if self._auto_mode() == "trigger":
            # Start still shows a translation immediately: one settle burst.
            self._begin_trigger()
        else:
            self._dispatch(force=True)

    # -- Luna trigger + wait-for-stable ---------------------------------
    @Slot()
    def triggerCapture(self) -> None:
        """Hotkey/portal trigger. In trigger mode: wait for the frame to
        settle, then OCR once. Otherwise: plain manual OCR."""
        self.requestOcrOnce()

    def requestOcrOnce(self) -> bool:
        """Start a capture trigger; return whether the request was accepted."""
        if self._shutdown_done:
            return False
        if not self._running or self._auto_mode() != "trigger":
            return self._request_ocr_once()
        return self._begin_trigger()

    def _begin_trigger(self) -> bool:
        if not self._running or self._shutdown_done:
            return False
        if self._region_stale_now():
            self._trigger_active = False
            self._pending_trigger = False
            self.toastRequested.emit(
                tr("Region does not match the capture source — pick it again", 'AppController'))
            return False
        if self._busy:
            self._pending_trigger = True
            return True
        # Each burst starts from the current pixels (Luna re-waits for
        # stability on every trigger instead of trusting the last frame).
        self._pending_trigger = False
        self.triggerResetRequested.emit()
        self._trigger_seq += 1
        seq = self._trigger_seq
        self._trigger_active = True
        self._stage = "settling"
        self.stateChanged.emit()
        try:
            delay = self.cfg.trigger_delay_for(self.profile)
        except Exception:
            delay = 0
        QTimer.singleShot(delay, lambda s=seq: self._trigger_poll(s))
        return True

    def _trigger_poll(self, seq: int | None = None) -> None:
        if (self._shutdown_done or not self._running
                or not self._trigger_active):
            return
        if seq is not None and seq != self._trigger_seq:
            return
        if self._busy:
            # A manual capture (or the previous poll) is in flight; retry.
            cur = self._trigger_seq if seq is None else seq
            QTimer.singleShot(
                self.cfg.fast_tick_for(self.profile),
                lambda s=cur: self._trigger_poll(s),
            )
            return
        self._dispatch(force=False)

    @Slot()
    def togglePause(self) -> None:
        self.resume() if not self._running else self.pause()

    def _request_ocr_once(self) -> bool:
        if self._shutdown_done:
            return False
        if self._region_stale_now():
            self.toastRequested.emit(
                tr("Region does not match the capture source — pick it again", 'AppController'))
            return False
        if self._busy:
            self._pending_once = True
            return True
        return self._dispatch(force=True)

    @Slot()
    def ocrOnce(self) -> None:
        self._request_ocr_once()

    def _portal_source(self) -> str:
        try:
            s = getattr(self.portal, "stream", None) if self.portal is not None else None
            return str(getattr(s, "source_type", "") or "")
        except Exception:
            return ""

    def _store_region(self, rect, window_local: bool, toast_msg: str) -> None:
        self.profile.region.x, self.profile.region.y, self.profile.region.w, self.profile.region.h = rect
        self.profile.region_window_local = bool(window_local)
        self._region_stale_muted = False
        self.profile.save()
        self._profile_editor.commitField("region", self.profile.region)
        self._clear_capture_preview()
        self._configure_worker()
        self._apply_overlay()
        self._unmute_overlap()
        self._update_overlay_overlap()
        self._reset_context()
        if window_local and bool(self._ov("overlay_show_region_edges", False)):
            # Wayland exposes no window position, so window-local rects have
            # no screen-space marker. Say so instead of looking broken.
            self.toastRequested.emit(
                tr("Region edges need screen coordinates — they stay hidden "
                "while a window part is pinned", 'AppController'))
        if self._running:
            self.toastRequested.emit(toast_msg)
            self.stateChanged.emit()
            # Immediately show whether the region yields anything, instead of
            # leaving the preview blank until the next poll tick.
            self.ocrOnce()
            return
        # Paused means off: store the region silently without translating.
        # The preview updates from the next resume; no overlay may pop up.
        clean = toast_msg.split(" — ", 1)[0]
        self.toastRequested.emit(clean or tr("Region updated", "AppController"))
        self.stateChanged.emit()

    @Slot()
    def pickRegion(self) -> None:
        # A pinned window's buffers are window-local: screen-space slurp
        # boxes cannot be mapped onto them (Wayland exposes no window
        # position), so draw on the window's own pixels instead.
        if self.portalPinned and self._portal_source() == "window":
            self.pickWindowRegion()
            return
        try:
            from .selector import RegionDialog
            rect = RegionDialog().pick()
        except Exception as e:
            self.toastRequested.emit(tr('Region picker failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not rect:
            return
        self._store_region(rect, False, tr("Region updated — capturing…", 'AppController'))

    def _live_portal_frame(self, timeout_ms: int = 1200):
        """Portal envelope with a real frame, briefly waking a paused stream.

        Pinning a window while paused pauses the PipeWire stream before the
        first buffer arrives, which left "Pick window part" staring at an
        empty frame forever. Resume for the picker action, wait for a buffer,
        then restore the paused state.
        """
        if not self.portalPinned:
            return self._portal_frame()
        was_paused = not self._running
        try:
            if self.portal is not None:
                self.portal.resume()
        except Exception:
            pass
        try:
            deadline = time.monotonic() + max(0.0, timeout_ms / 1000.0)
            frame = self._portal_frame()
            while (frame is None or
                   (isinstance(frame, dict) and frame.get("frame") is None)):
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.03)
                frame = self._portal_frame()
            return frame
        finally:
            if was_paused:
                self._pause_portal()

    @Slot()
    def pickWindowRegion(self) -> None:
        """Draw the OCR box on the pinned window's own frame (window-local)."""
        if not self.portalPinned or self._portal_source() != "window":
            self.toastRequested.emit(tr("Pin a window first, then pick its part", 'AppController'))
            return
        try:
            svc = CaptureService(self._wayland)
            svc.backend = (self.cfg.capture_backend or "auto").strip().lower()
            full = svc.grab_full(self._live_portal_frame())
        except Exception as e:
            self.toastRequested.emit(tr('Window capture failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if full is None:
            self.toastRequested.emit(tr("No window frame yet — wait a second and retry", 'AppController'))
            return
        try:
            from .selector import RegionDialog
            rect = RegionDialog().pick_from_image(full.png)
        except Exception as e:
            self.toastRequested.emit(tr('Region picker failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not rect:
            return
        self._store_region(rect, True, tr("Window part set — capturing…", 'AppController'))

    @Slot()
    def autoDetectRegion(self) -> None:
        try:
            portal_frame = self._live_portal_frame() if self.portalPinned else None
            svc = CaptureService(self._wayland)
            svc.backend = (self.cfg.capture_backend or "auto").strip().lower()
            box = svc.detect(self.profile, portal_frame)
        except Exception as e:
            self.toastRequested.emit(tr('Auto-detect failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not box:
            self.toastRequested.emit(tr("Auto-detect found nothing — use Pick region", 'AppController'))
            return
        # detect() returns window-local coords for a pinned window and
        # global screen coords for a positioned monitor.
        window_local = bool(isinstance(portal_frame, dict)
                            and portal_frame.get("source_type") == "window")
        self._store_region(box, window_local,
                           tr('Textbox set to {arg0} — capturing…', 'AppController').format(arg0=(tuple(box))))

    def _portal_restore_prepare(self, profile_name: str) -> None:
        setter = getattr(self.portal, "set_restore_profile", None)
        if callable(setter):
            try:
                setter(profile_name)
            except Exception:
                pass

    def _portal_restore_clear(self, profile: str | None = None,
                              source: str | None = None) -> None:
        try:
            from ..config import PortalRestoreTokenStore
            PortalRestoreTokenStore().clear(profile, source)
        except Exception:
            pass
        clearer = getattr(self.portal, "clear_restore_token", None)
        if callable(clearer):
            try:
                clearer(profile, source)
            except Exception:
                pass

    def _portal_after_selection(self, stream, profile_name: str,
                                prev_profile: str, prev_source: str) -> None:
        new_source = str(getattr(stream, "source_type", "") or "").strip()
        if new_source and prev_source and new_source != prev_source:
            # The user changed capture source: do not leave a restore token
            # for the old source behind for the next pin.
            owner = prev_profile or profile_name
            self._portal_restore_clear(owner, prev_source)
        self._portal_pinned_profile = profile_name

    @Slot()
    def selectPortal(self) -> None:
        self.selectPortalWindow()

    @Slot()
    def selectPortalWindow(self) -> None:
        if self.portal is None:
            self.toastRequested.emit(tr("Portal unavailable — using grim/mss fallback", 'AppController'))
            return
        profile_name = self.profile.name
        prev_profile = self._portal_pinned_profile
        prev_source = self._portal_source()
        self._portal_restore_prepare(profile_name)
        try:
            stream = self.portal.select(want_window=True)
            if not self._running:
                self._pause_portal()
            title = (getattr(stream, "title", "") or getattr(stream, "name", "") or "").strip()
            if self._is_own_window_title(title):
                # Pinning ourselves is a guaranteed OCR feedback loop (and a
                # common mis-click in a window list).
                try:
                    self.portal.close()
                except Exception:
                    pass
                new_source = str(getattr(stream, "source_type", "") or "window")
                self._portal_restore_clear(profile_name, new_source)
                if prev_source and (prev_profile != profile_name
                                    or prev_source != new_source):
                    self._portal_restore_clear(
                        prev_profile or profile_name, prev_source)
                self._portal_pinned_profile = ""
                self.toastRequested.emit(
                    tr("That is Crescent's own window — pick the game window", 'AppController'))
                self._after_source_change()
                return
            self._portal_after_selection(
                stream, profile_name, prev_profile, prev_source)
            hint = f"Pinned window: {title}" if title else "Portal window pinned — OCR follows it anywhere"
            self.toastRequested.emit(hint + tr(" — Pick region now draws on the window itself", 'AppController'))
        except Exception as e:
            self._portal_pinned_profile = ""
            self._portal_restore_clear(profile_name, "window")
            self.errorRaised.emit("Portal selection failed", str(e))
            self._set_error(str(e))
            # select() closes the previous stream first, so a cancelled
            # picker still means the source changed (usually to none).
            self._after_source_change()
            return
        self._after_source_change()

    @staticmethod
    def _is_own_window_title(title: str) -> bool:
        name = (title or "").strip().lower()
        return name in ("crescent", "crescent —", "crescent -") or name.startswith(
            ("crescent — ", "crescent - "))

    @Slot()
    def selectPortalMonitor(self) -> None:
        if self.portal is None:
            self.toastRequested.emit(tr("Portal unavailable — using grim/mss fallback", 'AppController'))
            return
        profile_name = self.profile.name
        prev_profile = self._portal_pinned_profile
        prev_source = self._portal_source()
        self._portal_restore_prepare(profile_name)
        try:
            stream = self.portal.select(want_window=False)
            if not self._running:
                self._pause_portal()
            self._portal_after_selection(
                stream, profile_name, prev_profile, prev_source)
            title = (getattr(stream, "title", "") or getattr(stream, "name", "") or "").strip()
            self.toastRequested.emit(tr('Pinned monitor: {arg0}', 'AppController').format(arg0=(title)) if title else tr("Portal monitor pinned", 'AppController'))
        except Exception as e:
            self._portal_pinned_profile = ""
            self._portal_restore_clear(profile_name, "monitor")
            self.errorRaised.emit("Portal selection failed", str(e))
            self._set_error(str(e))
            self._after_source_change()
            return
        self._after_source_change()

    @Slot()
    def clearPortalSource(self) -> None:
        profile_name = self.profile.name
        pinned_profile = self._portal_pinned_profile
        try:
            if self.portal is not None:
                self.portal.close()
        except Exception:
            pass
        self._portal_restore_clear(profile_name, None)
        if pinned_profile and pinned_profile != profile_name:
            self._portal_restore_clear(pinned_profile, None)
        self._portal_pinned_profile = ""
        was_running = self._running
        stale = self._region_stale_now()
        self._after_source_change()
        if not stale:
            self.toastRequested.emit(tr("Portal source cleared — using desktop capture", 'AppController'))
        elif not was_running:
            self.toastRequested.emit(
                tr("Portal source cleared — saved region is window-local, pick a screen region", 'AppController'))

    def _after_source_change(self) -> None:
        """A new source invalidates the frame gate and maybe the region.

        Window-local and screen-global regions are not interchangeable (a
        Wayland client cannot map one onto the other), so stop rather than
        silently OCR the wrong pixels.
        """
        self._notify_capture_skipped("Capture cancelled — capture source changed")
        self._region_stale_muted = False
        self._request_id += 1
        self._trigger_seq += 1
        self._trigger_active = False
        self._busy = False
        self._stage = "idle"
        self.resetStateRequested.emit()
        if self._running and self._region_stale_now():
            self.pause()
            self.toastRequested.emit(
                tr("Capture source changed — pick the region again", 'AppController'))
        self._sync_poll_interval()
        self.stateChanged.emit()
        if self._running:
            req_id = self._request_id
            QTimer.singleShot(120, lambda r=req_id: self._resume_tick(0, r))

    # -- profiles ------------------------------------------------------
    @Slot(str, result=bool)
    def switchProfile(self, name: str) -> bool:
        if not self._existing_profile(name):
            return False
        if name == self.profile.name:
            return True
        self.profile.last_used = time.time()
        self.profile.save()
        self.profile = Profile.load(name)
        self.profile.last_used = time.time()
        self.profile.save()
        self.cfg.active_profile = name
        self.cfg.save()
        self._settings.refresh()
        self._profile_editor.reload(self.profile)
        self._ensure_profile_order()
        self.profiles_model.setActive(name)
        self._sync_profile_dirty_indicator()
        self._clear_capture_preview()
        self._configure_worker()
        self._apply_overlay()
        self._unmute_overlap()
        self._update_overlay_overlap()
        self._reset_context()
        self._region_stale_muted = False
        if self._running and not self._use_hook_only() and self._region_stale_now():
            self.pause()
            self.toastRequested.emit(
                tr("This profile's region belongs to a pinned window — pick it again", 'AppController'))
        self._sync_hook_settings()
        self._sync_poll_interval()
        self.activeProfileChanged.emit()
        self.stateChanged.emit()
        return True

    @Slot(str, str)
    def setActiveLanguage(self, field: str, value: str) -> None:
        """Apply a language change from the header picker to this profile."""
        if field not in ("src_lang", "dst_lang"):
            return
        v = (value or "").strip()
        setattr(self.profile, field, v)
        self.profile.last_used = time.time()
        try:
            self.profile.save()
        except Exception:
            pass
        self._profile_editor.commitField(field, v)
        self.profiles_model.setActive(self.profile.name)
        self._configure_worker()
        self._apply_overlay()
        self._sync_poll_interval()
        self.stateChanged.emit()

    def _ensure_profile_order(self) -> None:
        try:
            names = list(Profile.list_names())
            order = list(getattr(self.cfg, "profile_order", None) or [])
            # Drop deleted, append new in current (creation) order.
            order = [n for n in order if n in names]
            for n in names:
                if n not in order:
                    order.append(n)
            if order != list(getattr(self.cfg, "profile_order", []) or []):
                self.cfg.profile_order = order
                try:
                    self.cfg.save()
                except Exception:
                    pass
            self.profiles_model.reload(order or None)
            self.profiles_model.setActive(self.cfg.active_profile)
        except Exception:
            pass

    def _existing_profile(self, name: str) -> bool:
        return bool(profile_name_is_valid(name) and name in Profile.list_names())

    def _invalid_profile_name(self, name) -> bool:
        if profile_name_is_valid(name):
            return False
        # Protocol/plain fallback: the translation catalogs are generated
        # separately, and an invalid name must still surface clearly.
        self.toastRequested.emit("Invalid profile name")
        return True

    @Slot(str)
    def createProfile(self, name: str) -> None:
        if self._invalid_profile_name(name):
            return
        if self._existing_profile(name) or (config_dir() / "profiles" / f"{name}.json").exists():
            self.toastRequested.emit(tr("Profile '{arg0}' already exists", 'AppController').format(arg0=(name)))
            return
        # Ensure the current profile (e.g. default on a fresh install) exists on
        # disk first so it keeps its leading slot in profile_order.
        cur_path = config_dir() / "profiles" / f"{self.profile.name}.json"
        if not cur_path.exists():
            try:
                self.profile.save()
            except Exception:
                pass
        p = Profile(name=name, created_at=time.time())
        p.save()
        try:
            order = list(getattr(self.cfg, "profile_order", None) or list(Profile.list_names()))
            if self.profile.name not in order:
                order.insert(0, self.profile.name)
            if name not in order:
                order.append(name)
            self.cfg.profile_order = order
            self.cfg.save()
        except Exception:
            pass
        self.profiles_model.reload(self.cfg.profile_order)
        self.switchProfile(name)
        self.toastRequested.emit(tr("Created profile '{arg0}'", 'AppController').format(arg0=(name)))

    @Slot(int, int)
    def moveProfile(self, from_row: int, to_row: int) -> None:
        try:
            self.profiles_model.move(int(from_row), int(to_row))
            self.cfg.profile_order = list(self.profiles_model.names)
            self.cfg.save()
        except Exception:
            pass
        self.stateChanged.emit()

    @Slot(str)
    def duplicateProfile(self, name: str) -> None:
        if not self._existing_profile(name):
            return
        src = Profile.load(name)
        number = 1
        while True:
            suffix = "-copy" if number == 1 else f"-copy-{number}"
            new_name = name[:PROFILE_NAME_MAX_LENGTH - len(suffix)] + suffix
            if (profile_name_is_valid(new_name)
                    and not (config_dir() / "profiles" / f"{new_name}.json").exists()):
                break
            number += 1
        src.name = new_name
        src.last_used = 0.0
        src.created_at = time.time()
        src.save()
        try:
            order = list(getattr(self.cfg, "profile_order", None) or list(self.profiles_model.names))
            if new_name not in order:
                try:
                    idx = order.index(name)
                    order.insert(idx + 1, new_name)
                except ValueError:
                    order.append(new_name)
            self.cfg.profile_order = order
            self.cfg.save()
        except Exception:
            pass
        self.profiles_model.reload(self.cfg.profile_order)
        self.toastRequested.emit(tr("Duplicated as '{arg0}'", 'AppController').format(arg0=(new_name)))

    @Slot(str, str)
    def renameProfile(self, old: str, new: str) -> None:
        if not isinstance(new, str) or not new.strip():
            self.toastRequested.emit(tr("Profile name cannot be empty", 'AppController'))
            return
        if self._invalid_profile_name(new):
            return
        if new == old or not self._existing_profile(old):
            return
        old_path = config_dir() / "profiles" / f"{old}.json"
        new_path = config_dir() / "profiles" / f"{new}.json"
        if new_path.exists():
            self.toastRequested.emit(tr("Profile '{arg0}' already exists", 'AppController').format(arg0=(new)))
            return
        p = Profile.load(old)
        p.name = new
        p.save()
        try:
            old_path.unlink(missing_ok=True)
        except Exception:
            pass
        if self.cfg.active_profile == old:
            self.cfg.active_profile = new
            self.cfg.save()
            self.profile.name = new
            self.profile.save()
            self._profile_editor.commitField("name", new)
            self._settings.refresh()
            self._configure_worker()
            self._reset_context()
            self._sync_poll_interval()
        try:
            order = list(getattr(self.cfg, "profile_order", None) or list(self.profiles_model.names))
            if old in order:
                order[order.index(old)] = new
            else:
                order.append(new)
            self.cfg.profile_order = order
            self.cfg.save()
        except Exception:
            pass
        self.profiles_model.reload(self.cfg.profile_order)
        self.profiles_model.setActive(self.cfg.active_profile)
        self.toastRequested.emit(tr("Renamed profile to '{arg0}'", 'AppController').format(arg0=(new)))
        self.activeProfileChanged.emit()
        self.stateChanged.emit()

    @Slot(str)
    def deleteProfile(self, name: str) -> None:
        if not self._existing_profile(name):
            return
        names = Profile.list_names()
        if len(names) <= 1:
            self.toastRequested.emit(tr("Cannot delete the last profile", 'AppController'))
            return
        if self.cfg.active_profile == name:
            # Switch first: switchProfile() saves the outgoing profile to
            # record last_used, which would resurrect a file deleted first.
            remaining = [n for n in (self.cfg.profile_order or names) if n != name and n in names]
            if not remaining:
                remaining = [n for n in names if n != name]
            if remaining:
                self.switchProfile(remaining[0])
        try:
            (config_dir() / "profiles" / f"{name}.json").unlink(missing_ok=True)
        except Exception:
            pass
        try:
            order = [n for n in (getattr(self.cfg, "profile_order", None) or []) if n != name]
            self.cfg.profile_order = order
            self.cfg.save()
        except Exception:
            pass
        self.profiles_model.reload(self.cfg.profile_order)
        self.profiles_model.setActive(self.cfg.active_profile)
        self.toastRequested.emit(tr("Deleted profile '{arg0}'", 'AppController').format(arg0=(name)))

    @Slot()
    def discardProfile(self) -> None:
        self._profile_editor.discard()
        self._sync_profile_dirty_indicator()
        self.toastRequested.emit(tr("Profile changes discarded", 'AppController'))
        self.stateChanged.emit()

    @Slot()
    def resetProfileOverrides(self) -> None:
        """Reset every per-profile override in the draft (not saved yet)."""
        self._profile_editor.resetAllOverrides()
        self._sync_profile_dirty_indicator()
        if self._profile_editor.dirty:
            self.toastRequested.emit(
                tr("Profile overrides reset — Save profile to apply", 'AppController'))
        else:
            self.toastRequested.emit(tr("Profile already uses global defaults", 'AppController'))
        self.stateChanged.emit()

    def _sync_profile_dirty_indicator(self) -> None:
        try:
            self.profiles_model.setDirty(bool(self._profile_editor.dirty))
        except Exception:
            pass

    def _sync_theme_preview(self) -> None:
        """Mirror theme/accent draft as a preview without committing it."""
        if getattr(self, "_shutdown_done", False):
            return
        try:
            values = self._settings.values or {}
            theme = str(values.get("theme", self.cfg.theme) or self.cfg.theme)
            accent = str(values.get("accent", self.cfg.accent) or self.cfg.accent)
        except Exception:
            return
        try:
            self._colors.setFlavor(theme)
            self._colors.setAccent(accent)
        except Exception:
            pass

    @Slot()
    def saveProfile(self) -> None:
        self._profile_editor.save()
        self.profile.last_used = time.time()
        self.profile.save()
        self._ensure_profile_order()
        self.profiles_model.setActive(self.profile.name)
        self._sync_profile_dirty_indicator()
        self._configure_worker()
        self._apply_overlay()
        self._unmute_overlap()
        self._update_overlay_overlap()
        self._reset_context()
        self._sync_hook_settings()
        self._sync_poll_interval()
        self.toastRequested.emit(tr("Profile saved", 'AppController'))
        self.stateChanged.emit()

    # -- settings ------------------------------------------------------
    def _reload_provider_model_from_config(self) -> None:
        old_names = {str(n).lower() for n in self._providers.names}
        try:
            self._providers.setInstances(self.cfg.effective_providers())
        except Exception:
            self._providers.setInstances(self.cfg.providers)
        new_names = {str(n).lower() for n in self._providers.names}
        for gone in sorted(old_names - new_names):
            self._cancel_provider_test_snapshots(gone)

    def _enabled_draft_providers(self) -> list[str]:
        try:
            draft = self._settings.effectiveProviders()
        except Exception:
            draft = []
        if draft:
            return [p.name for p in draft if p.enabled]
        return list(self._providers.enabledNames)

    def _active_chain_entries(self) -> list[dict]:
        try:
            providers = self.cfg.effective_providers()
        except Exception:
            providers = []
        active = [p for p in providers if p.enabled]
        out: list[dict] = []
        for pos, p in enumerate(active, start=1):
            out.append({
                "position": pos,
                "name": str(p.name or ""),
                "type": str(p.type or ""),
                "model": str(p.model or ""),
                "keyCount": len(p.keys or []),
                "label": ProviderModel.instance_display(
                    p.name, p.type, p.model),
            })
        return out

    @Slot()
    def saveSettings(self) -> None:
        if not self._providers.enabledNames or not self._enabled_draft_providers():
            # TranslatorChain treats an empty chain as a request for Google.
            # Never turn "all disabled" into an unexpected external request.
            self.toastRequested.emit(tr("Enable at least one translation provider before saving", 'AppController'))
            return
        self._settings.setValue("translators", self._providers.enabledNames)
        self._settings.save()
        try:
            apply_locale(getattr(self.cfg, "locale", "system"))
        except Exception:
            pass
        self._reload_provider_model_from_config()
        self._colors.setFlavor(self.cfg.theme)
        self._colors.setAccent(self.cfg.accent)
        self._profile_editor.refreshGlobals()
        self.shortcutsChanged.emit()
        self.history_model.setLimit(max(20, int(self.cfg.history_limit)))
        self._sync_hook_settings()
        self._sync_poll_interval()
        self._apply_overlay()
        self._configure_worker()
        self._reset_context()
        self._apply_network()
        self._apply_global_hotkeys()
        self._refresh_capabilities()
        self._profile_autoswitch_last_sig = None
        self._apply_profile_watch_timer()
        self.refreshPlugins()
        self.providersChanged.emit()
        self.settingsSaved.emit()
        self._unmute_overlap()
        self._update_overlay_overlap()
        self.toastRequested.emit(tr("Settings saved", 'AppController'))
        self.stateChanged.emit()

    @Slot()
    def discardSettings(self) -> None:
        """Explicit discard alias for the settings unsaved-changes bar."""
        self.revertSettings()

    @Slot()
    def revertSettings(self) -> None:
        self._settings.revert()
        self._colors.setFlavor(self.cfg.theme)
        self._colors.setAccent(self.cfg.accent)
        self._profile_editor.refreshGlobals()
        self.shortcutsChanged.emit()
        self._reload_provider_model_from_config()
        self.providersChanged.emit()
        self.history_model.setLimit(max(20, int(self.cfg.history_limit)))
        self._sync_hook_settings()
        self._sync_poll_interval()
        self._apply_overlay()
        self._configure_worker()
        self._reset_context()
        self._apply_network()
        self._apply_global_hotkeys()
        self._refresh_capabilities()
        self._profile_autoswitch_last_sig = None
        self._apply_profile_watch_timer()
        self.refreshPlugins()
        self._unmute_overlap()
        self._update_overlay_overlap()
        self.toastRequested.emit(tr("Settings reverted", 'AppController'))
        self.stateChanged.emit()

    @Slot()
    def resetSettingsToDefaults(self) -> None:
        self._settings.resetAll()
        # Any in-flight provider test targets the discarded draft chain.
        for name in list(self._providers.names):
            self._cancel_provider_test_snapshots(name)
        # Draft providers follow the default chain.
        try:
            self._providers.setInstances([
                ProviderConfig(name="google", type="google", enabled=True)],
                preserve_status=False)
        except Exception:
            pass
        self._sync_providers()
        try:
            self._colors.setFlavor(str(self._settings.values.get("theme", "graphite")))
            self._colors.setAccent(str(self._settings.values.get("accent", "amber")))
        except Exception:
            pass
        self._profile_editor.refreshGlobals()
        self._plugins_entries = [
            {**entry, "enabled": False, "loaded": False, "status": "disabled",
             "error": "", "providers": [], "translatorCount": 0}
            if isinstance(entry, dict) else entry
            for entry in self._plugins_entries
        ]
        self.refreshPlugins()
        self.providersChanged.emit()
        self.toastRequested.emit(tr("Settings reset to defaults — Save to apply", 'AppController'))
        self.stateChanged.emit()

    @Slot(str)
    def setTheme(self, flavor: str) -> None:
        self._settings.setValue("theme", flavor)
        # Live preview only; Save commits cfg.theme, Discard restores it.
        self._colors.setFlavor(flavor)
        self.stateChanged.emit()

    @Slot(str)
    def setAccent(self, accent: str) -> None:
        self._settings.setValue("accent", accent)
        # Live preview only; Save commits cfg.accent, Discard restores it.
        self._colors.setAccent(accent)
        self.stateChanged.emit()

    @Slot(str)
    def addProvider(self, name: str) -> None:
        self._providers.add(name)
        self._sync_providers()

    @Slot(str, str, result=str)
    def addProviderInstance(self, provider_type: str, name: str = "") -> str:
        raw_type = str(provider_type or "").strip()
        if not raw_type:
            return ""
        ptype, model_override, _provided = _parse_legacy_provider_name(raw_type)
        base_name = str(name or "").strip() or (ptype or raw_type)
        final_name = self._providers.uniqueName(base_name)
        instance = ProviderConfig(
            name=final_name,
            type=ptype or raw_type,
            enabled=True,
            model=model_override,
        )
        if not self._providers.addInstance(instance):
            return ""
        self._sync_providers()
        return final_name

    @Slot(int)
    def removeProvider(self, row: int) -> None:
        instance = self._providers.instanceAt(row)
        if instance is not None:
            self._cancel_provider_test_snapshots(instance.name)
        self._providers.removeAt(row)
        self._sync_providers()

    @Slot(int)
    def moveProviderUp(self, row: int) -> None:
        self._providers.moveUp(row)
        self._sync_providers()

    @Slot(int)
    def moveProviderDown(self, row: int) -> None:
        self._providers.moveDown(row)
        self._sync_providers()

    @Slot(int, bool)
    def setProviderEnabled(self, row: int, enabled: bool) -> None:
        self._providers.setEnabled(row, enabled)
        self._sync_providers()

    def _sync_providers(self) -> None:
        try:
            incoming = self._providers.toConfigs()
            reconciled = self._settings.setProviderInstances(incoming)
            if isinstance(reconciled, list):
                incoming_names = [p.name for p in incoming]
                reconciled_names = [p.name for p in reconciled]
                reconciled_enabled = [bool(p.enabled) for p in reconciled]
                incoming_enabled = [bool(p.enabled) for p in incoming]
                if (incoming_names != reconciled_names
                        or incoming_enabled != reconciled_enabled
                        or len(reconciled) != len(incoming)):
                    self._providers.setInstances(
                        reconciled, preserve_status=True)
                else:
                    self._providers.applyReconciledInstances(incoming, reconciled)
        except Exception:
            self._settings.setValue("translators", self._providers.enabledNames)
        self.providersChanged.emit()
        self.stateChanged.emit()

    @Slot(int, str, str, result=bool)
    def setProviderField(self, row: int, field: str, value: str) -> bool:
        before = self._providers.instanceAt(row)
        ok = self._providers.setField(row, field, value)
        if ok:
            field_name = str(field or "").strip()
            after = self._providers.instanceAt(row)
            if field_name == "name" and before is not None:
                if (after is not None
                        and after.name.lower() != before.name.lower()):
                    self._cancel_provider_test_snapshots(before.name)
            elif (field_name == "type" and before is not None
                    and after is not None
                    and (after.type.lower() != before.type.lower()
                         or after.model != before.model)):
                self._cancel_provider_test_snapshots(before.name)
            self._sync_providers()
        return ok

    @Slot(int, "QVariant", result=bool)
    def setProviderKeys(self, row: int, keys) -> bool:
        ok = self._providers.setKeys(row, keys)
        if ok:
            self._sync_providers()
        return ok

    @Slot(int, int, str, result=bool)
    def setProviderKey(self, row: int, key_index: int, value: str) -> bool:
        ok = self._providers.setKey(row, key_index, value)
        if ok:
            self._sync_providers()
        return ok

    @Slot(int, result=int)
    def addProviderKey(self, row: int) -> int:
        index = self._providers.addKey(row, "")
        if index >= 0:
            self._sync_providers()
        return index

    @Slot(int, int, result=bool)
    def removeProviderKey(self, row: int, key_index: int) -> bool:
        ok = self._providers.removeKey(row, key_index)
        if ok:
            self._sync_providers()
        return ok

    @Slot(int, str, "QVariant", result=bool)
    def setProviderOption(self, row: int, key: str, value) -> bool:
        ok = self._providers.setOption(row, key, value)
        if ok:
            self._sync_providers()
        return ok

    @Slot(str)
    def testProvider(self, name: str) -> None:
        # Test the values on screen, not the last saved config: a provider
        # test exists precisely to validate an edit before saving it.
        vals = self._settings.values
        nl = (name or "").strip().lower()
        wanted = str(name or "").strip()
        self._provider_test_snapshots.setdefault(nl, []).append({
            "name": wanted,
            "secrets": self._collect_provider_secret_values(),
            "canceled": False,
            "row_existed": self._provider_name_exists(name),
        })
        self._providers.setStatus(name, "checking", "Testing…")
        self._provider_test_results[nl] = {"status": "checking", "detail": "Testing…"}
        try:
            self.pluginDraftEnabled.emit(self._draft_enabled_plugins())
        except Exception:
            pass
        try:
            draft_providers = self._settings.effectiveProviders()
        except Exception:
            draft_providers = []
        try:
            self.providerDraftProviders.emit(
                [p.to_dict() for p in draft_providers])
        except Exception:
            pass
        instance = None
        for p in draft_providers:
            if p.name == wanted or p.name.lower() == wanted.lower():
                instance = p
                break
        if instance is not None:
            itype = str(instance.type or "").strip().lower()
            keys = list(getattr(instance, "keys", None) or [])
            key = str(keys[0]) if keys else ""
            if itype == "openai-compat" or itype.startswith(("llm:", "openai-compat:")):
                host = instance.endpoint
                model = instance.model
            elif itype == "deepl":
                host, model = "", ""
            elif itype in ("libre", "lingva"):
                host, model, key = instance.endpoint, "", ""
            elif itype.startswith("ollama") or itype in ("milmmt", "translategemma"):
                host = instance.endpoint
                model = instance.model
                key = ""
            else:
                host = instance.endpoint
                model = instance.model
            self.providerCheckRequested.emit(name, host, model, key)
            self.providersChanged.emit()
            return
        if nl == "openai-compat" or nl.startswith(("llm:", "openai-compat:")):
            host = str(vals.get("openai_endpoint", "") or "")
            model = str(vals.get("openai_model", "") or "")
            key = str(vals.get("openai_api_key", "") or "")
        elif nl == "libre":
            host = str(vals.get("libre_host", "") or "")
            model = ""
            key = ""
        elif nl == "lingva":
            host = str(vals.get("lingva_host", "") or "")
            model = ""
            key = ""
        else:
            host = str(vals.get("ollama_host", "") or "")
            model = str(vals.get("ollama_model", "") or "")
            key = str(vals.get("deepl_api_key", "") or "")
        self.providerCheckRequested.emit(name, host, model, key)
        self.providersChanged.emit()

    @Slot()
    def refreshOllamaModels(self) -> None:
        self.ollamaModelsRequested.emit(self._settings.values["ollama_host"])

    @Slot(int)
    def refreshOllamaModelsForRow(self, row: int) -> None:
        host = ""
        instance = self._providers.instanceAt(row)
        if instance is not None and str(instance.endpoint or "").strip():
            host = str(instance.endpoint or "").strip()
        if not host:
            host = str(self._settings.values.get("ollama_host", "") or "")
        self.ollamaModelsRequested.emit(host)

    @Slot()
    def refreshCacheStats(self) -> None:
        if self._shutdown_done:
            return
        self._cache_stats_id += 1
        self.cacheStatsRequested.emit(self._cache_stats_id)

    @Slot()
    def clearTranslationCache(self) -> None:
        if self._shutdown_done:
            return
        self._cache_clear_id += 1
        self._cache_clearing = True
        self.cacheChanged.emit()
        self.cacheClearRequested.emit(self._cache_clear_id)

    # -- Argos offline model manager ---------------------------------------
    @Slot()
    def refreshArgosModels(self) -> None:
        if self._shutdown_done:
            return
        self._argos_list_id += 1
        self._argos_error = ""
        self.argosChanged.emit()
        self.argosListRequested.emit(self._argos_list_id)

    @Slot()
    def refreshArgos(self) -> None:
        self.refreshArgosModels()

    @Slot(str, str, result=bool)
    def installArgosPair(self, from_lang: str, to_lang: str) -> bool:
        if self._shutdown_done:
            return False
        from ..translate.argos import normalize_code
        from_code = normalize_code(from_lang)
        to_code = normalize_code(to_lang)
        if not from_code or not to_code:
            message = (
                tr('Unsupported Argos language pair {arg0!r} → {arg1!r}; choose supported languages from the language list.', 'AppController').format(arg0=(from_lang), arg1=(to_lang)))
            self._argos_error = message
            self._diagnostics_report = self._build_report()
            self.argosChanged.emit()
            self.toastRequested.emit(message)
            return False
        if from_code == to_code:
            message = tr("Argos source and target languages must differ", 'AppController')
            self._argos_error = message
            self.argosChanged.emit()
            self.toastRequested.emit(message)
            return False
        if self._argos_busy:
            self.toastRequested.emit(
                tr("Another Argos model operation is already running", 'AppController'))
            return False
        self._argos_install_id += 1
        self._argos_busy = True
        self._argos_operation = "install"
        self._argos_progress = 0.0
        self._argos_stage = tr("Queued", 'AppController')
        self._argos_error = ""
        self.argosChanged.emit()
        self.argosInstallRequested.emit(
            self._argos_install_id, from_code, to_code)
        return True

    @Slot(str, str, result=bool)
    def removeArgosPair(self, from_lang: str, to_lang: str = "") -> bool:
        if self._shutdown_done:
            return False
        from ..translate.argos import normalize_code
        raw_from = str(from_lang or "").strip()
        raw_to = str(to_lang or "").strip()
        if not raw_to and "-" in raw_from:
            raw_from, raw_to = raw_from.split("-", 1)
        from_code = normalize_code(raw_from)
        to_code = normalize_code(raw_to)
        if not from_code or not to_code:
            message = (
                tr('Unsupported Argos language pair {arg0!r} → {arg1!r}; specify both source and target languages.', 'AppController').format(arg0=(from_lang), arg1=(to_lang)))
            self._argos_error = message
            self._diagnostics_report = self._build_report()
            self.argosChanged.emit()
            self.toastRequested.emit(message)
            return False
        if self._argos_busy:
            self.toastRequested.emit(
                tr("Another Argos model operation is already running", 'AppController'))
            return False
        self._argos_remove_id += 1
        self._argos_busy = True
        self._argos_operation = "remove"
        self._argos_progress = 0.0
        self._argos_stage = tr("Queued", 'AppController')
        self._argos_error = ""
        self.argosChanged.emit()
        self.argosRemoveRequested.emit(
            self._argos_remove_id, from_code, to_code)
        return True

    @Slot()
    def cancelArgosOperation(self) -> None:
        if self._shutdown_done or not self._argos_busy:
            return
        self._argos_stage = tr("Cancelling…", 'AppController')
        self.argosChanged.emit()
        self.argosCancelRequested.emit()

    # -- history -------------------------------------------------------
    @staticmethod
    def _resolve_export_target(path: str, selected_filter: str) -> tuple[str, str]:
        low = path.lower()
        for ext in (".json", ".srt", ".txt", ".csv"):
            if low.endswith(ext):
                return path, ext[1:]
        flt = (selected_filter or "").lower()
        if "json" in flt:
            return path + ".json", "json"
        if "srt" in flt:
            return path + ".srt", "srt"
        if "txt" in flt:
            return path + ".txt", "txt"
        return path + ".csv", "csv"

    def _export_history_prompt(self, title: str, default_name: str, entries=None) -> None:
        try:
            from PySide6.QtWidgets import QFileDialog
            path, selected_filter = QFileDialog.getSaveFileName(
                None, title,
                str(Path.home() / default_name),
                "CSV (*.csv);;JSON (*.json);;SRT (*.srt);;TXT (*.txt)")
        except Exception as e:
            self.toastRequested.emit(tr('Export failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not path:
            return
        resolved_path, fmt = self._resolve_export_target(path, selected_filter)
        self._write_history(resolved_path, fmt, entries=entries)

    @Slot()
    def exportHistoryDialog(self) -> None:
        self._export_history_prompt("Export history", "crescent-history.csv")

    @Slot()
    def exportFilteredHistoryDialog(self) -> None:
        self._export_history_prompt(
            "Export filtered history",
            "crescent-history-filtered.csv",
            entries=self.history_filter.filteredEntries(),
        )

    @staticmethod
    def _srt_ts(seconds: float) -> str:
        ms = max(0, int(seconds * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    @staticmethod
    def _srt_clean(text: str) -> str:
        return "\n".join(line for line in str(text or "").splitlines() if line.strip())

    def _write_history(self, path: str, fmt: str, entries=None) -> None:
        try:
            entries = self.history.entries if entries is None else list(entries)
            if fmt == "json":
                data = [asdict(e) for e in entries]
                Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            elif fmt == "srt":
                lines: list[str] = []
                origin = entries[0].t if entries else 0.0
                for i, e in enumerate(entries):
                    start = max(0.0, e.t - origin)
                    end = start + 2.0
                    if i + 1 < len(entries):
                        next_start = max(0.0, entries[i + 1].t - origin)
                        if next_start > start:
                            end = min(end, max(start + 0.05, next_start - 0.01))
                    lines.append(str(i + 1))
                    lines.append(f"{self._srt_ts(start)} --> {self._srt_ts(end)}")
                    src_clean = self._srt_clean(e.src)
                    dst_clean = self._srt_clean(e.dst)
                    if src_clean:
                        lines.append(src_clean)
                    if dst_clean:
                        lines.append(dst_clean)
                    lines.append("")
                Path(path).write_text("\n".join(lines), encoding="utf-8")
            elif fmt == "txt":
                lines = [f"[{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(e.t))}] [{e.provider}]\n{e.src}\n{e.dst}\n" for e in entries]
                Path(path).write_text("\n".join(lines), encoding="utf-8")
            else:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["time", "src", "dst", "provider", "ocr_engine", "latency_ms"])
                    for e in entries:
                        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.t)),
                                    e.src, e.dst, e.provider, e.ocr_engine,
                                    int(getattr(e, "latency_ms", 0) or 0)])
            self.toastRequested.emit(tr('Exported {arg0} lines', 'AppController').format(arg0=(len(entries))))
        except Exception as e:
            self.toastRequested.emit(tr('Export failed: {arg0}', 'AppController').format(arg0=(e)))

    @Slot()
    def clearHistory(self) -> None:
        self.history_model.clear()
        self.history.save()
        self.historyChanged.emit()
        self.toastRequested.emit(tr("History cleared", 'AppController'))

    # -- translation memory (editable overrides + exchange) ----------------
    def _override_langs(self, src: str, src_lang: str = "",
                        dst_lang: str = "") -> tuple[str, str]:
        sl = str(src_lang or "").strip()
        dl = str(dst_lang or "").strip()
        try:
            if not sl:
                sl, _ = self.cfg.resolve_src_lang(self.profile, src)
            if not dl:
                dl = self.cfg.dst_for(self.profile) or self.cfg.dst_lang or ""
        except Exception:
            pass
        return sl, dl

    def _refresh_tm_ui(self) -> None:
        try:
            self._update_tm_capability()
            self._diagnostics_report = self._build_report()
        except Exception:
            pass
        self.translationMemoryChanged.emit()
        self.stateChanged.emit()

    def _set_override_error(self, message: str) -> bool:
        text = str(message or "")
        self._override_error = text
        if text:
            self.toastRequested.emit(text)
        self.stateChanged.emit()
        return False

    @Slot()
    def clearTranslationOverrideError(self) -> None:
        if self._override_error:
            self._override_error = ""
            self.stateChanged.emit()

    def _sync_after_override(self, src_text: str, dst_text: str,
                             src_lang: str, dst_lang: str, *,
                             row_entry=None) -> None:
        """Keep live display, overlay, quick result, TTS and clipboard in sync."""
        last_entry = self.history.last()
        live_matches = (
            self._last_src.strip() == src_text
            or (row_entry is not None and row_entry is last_entry)
            or (last_entry is not None
                and last_entry.src.strip() == src_text))
        if live_matches:
            self._last_src = src_text
            self._last_dst = dst_text
            self._last_provider = "memory"
            if src_lang:
                self._last_src_lang = src_lang
            self._overlay_text(src_text, dst_text, "memory")
            self._auto_output(src_text, dst_text)
            self.translationReady.emit()
        if self._quick_src.strip() == src_text and self._quick_dst:
            self._quick_dst = dst_text
            self._quick_provider = "memory"
        self.historyChanged.emit()
        self._refresh_tm_ui()

    def _edit_history_override(self, row: int, new_dst: str) -> bool:
        if self._shutdown_done:
            return False
        entry = self.history_model.entryAt(int(row))
        if entry is None:
            return self._set_override_error(tr("Select a history line to edit", 'AppController'))
        src_text = entry.src
        clean = str(new_dst or "").strip()
        if not clean:
            return self._set_override_error(tr("Translation cannot be empty", 'AppController'))
        sl, dl = self._override_langs(
            src_text, getattr(entry, "src_lang", ""),
            getattr(entry, "dst_lang", ""))
        if not sl or not dl:
            return self._set_override_error(
                tr("Select source and target languages before saving an override", 'AppController'))
        try:
            stored = self.translation_memory.add(
                sl, dl, src_text, clean, provider="memory",
                note="history override")
        except Exception as exc:
            return self._set_override_error(
                tr('Override failed: {arg0}', 'AppController').format(arg0=(str(exc)[:160])))
        if stored is None:
            return self._set_override_error(
                tr("Override failed: invalid source text", 'AppController'))
        if not self.history_model.updateEntry(
                int(row), clean, provider="memory", src_lang=sl,
                dst_lang=dl, edited=True):
            return self._set_override_error(
                tr("Override failed: history line is no longer available", 'AppController'))
        try:
            self.history.save()
        except Exception:
            pass
        self._override_error = ""
        self._sync_after_override(
            src_text, clean, sl, dl, row_entry=entry)
        self.toastRequested.emit(tr("Override saved to translation memory", 'AppController'))
        return True

    @Slot(int, str, result=bool)
    def editHistoryTranslation(self, row: int, new_dst: str) -> bool:
        """Edit a history line and store/update its exact TM override."""
        return self._edit_history_override(row, new_dst)

    @Slot(int, str, result=bool)
    def editHistoryEntry(self, row: int, new_dst: str) -> bool:
        return self._edit_history_override(row, new_dst)

    @Slot(int, str, result=bool)
    def overrideHistoryLine(self, row: int, new_dst: str) -> bool:
        return self._edit_history_override(row, new_dst)

    @Slot(str, str, str, str, result=bool)
    def saveTranslationOverride(self, src: str, dst: str,
                                src_lang: str = "",
                                dst_lang: str = "") -> bool:
        """Store an override by source text and update matching history rows."""
        if self._shutdown_done:
            return False
        src_text = str(src or "").strip()
        dst_text = str(dst or "").strip()
        if not src_text or not dst_text:
            return self._set_override_error(
                tr("Source and translation cannot be empty", 'AppController'))
        sl, dl = self._override_langs(src_text, src_lang, dst_lang)
        if not sl or not dl:
            return self._set_override_error(
                tr("Select source and target languages before saving an override", 'AppController'))
        try:
            stored = self.translation_memory.add(
                sl, dl, src_text, dst_text, provider="memory",
                note="user override")
        except Exception as exc:
            return self._set_override_error(
                tr('Override failed: {arg0}', 'AppController').format(arg0=(str(exc)[:160])))
        if stored is None:
            return self._set_override_error(
                tr("Override failed: invalid source text", 'AppController'))
        try:
            for row in range(self.history_model.rowCount()):
                e = self.history_model.entryAt(row)
                if e is not None and e.src.strip() == src_text:
                    self.history_model.updateEntry(
                        row, dst_text, provider="memory", src_lang=sl,
                        dst_lang=dl, edited=True)
            self.history.save()
        except Exception:
            pass
        self._override_error = ""
        self._sync_after_override(
            src_text, dst_text, sl, dl,
            row_entry=self.history.last() if (
                self.history.last() is not None
                and self.history.last().src.strip() == src_text) else None)
        self.toastRequested.emit(tr("Override saved to translation memory", 'AppController'))
        return True

    @Slot(str, result=bool)
    def editLastTranslation(self, new_dst: str) -> bool:
        """Inline edit the current live translation as a TM override."""
        if self._shutdown_done:
            return False
        src_text = self._last_src.strip()
        if not src_text:
            return self._set_override_error(tr("No translation to edit yet", 'AppController'))
        return self.saveTranslationOverride(
            src_text, new_dst, self._last_src_lang)

    @Slot(str, str, str, result=bool)
    def removeTranslationMemoryOverride(self, src_lang: str,
                                        dst_lang: str = "",
                                        src: str = "") -> bool:
        if self._shutdown_done:
            return False
        try:
            removed = self.translation_memory.remove(src_lang, dst_lang, src)
        except Exception as exc:
            self.toastRequested.emit(tr('Override removal failed: {arg0}', 'AppController').format(arg0=(str(exc)[:160])))
            return False
        if removed:
            self._refresh_tm_ui()
            self.toastRequested.emit(tr("Translation memory entry removed", 'AppController'))
        return bool(removed)

    @Slot(result=bool)
    def clearTranslationMemory(self) -> bool:
        if self._shutdown_done:
            return False
        try:
            self.translation_memory.clear()
        except Exception as exc:
            self.toastRequested.emit(tr('Translation memory clear failed: {arg0}', 'AppController').format(arg0=(str(exc)[:160])))
            return False
        self._refresh_tm_ui()
        self.toastRequested.emit(tr("Translation memory cleared", 'AppController'))
        return True

    def translationMemoryEntries(self, query: str = "", src_lang: str = "",
                                 dst_lang: str = "") -> list[dict]:
        try:
            entries = self.translation_memory.search(
                query, src_lang=src_lang or None,
                dst_lang=dst_lang or None) if query else self.translation_memory.list(
                    src_lang=src_lang or None, dst_lang=dst_lang or None)
            return [e.to_dict() for e in entries]
        except Exception:
            return []

    @Slot(str, str)
    def importTranslationMemory(self, path: str, kind: str = "auto") -> None:
        if self._shutdown_done:
            return
        source = str(path or "").strip()
        if not source:
            self.toastRequested.emit(tr("No translation memory file selected", 'AppController'))
            return
        self._tm_import_id += 1
        req_id = self._tm_import_id
        self.translationMemoryImportRequested.emit(
            req_id, source, str(kind or "auto"),
            str(self.translation_memory.path))

    @Slot(str, str)
    def exportTranslationMemory(self, path: str, kind: str = "auto") -> None:
        if self._shutdown_done:
            return
        dest = str(path or "").strip()
        if not dest:
            self.toastRequested.emit(tr("No export path selected", 'AppController'))
            return
        if kind == "auto" or not kind:
            low = dest.lower()
            kind = "tmx" if low.endswith((".tmx", ".xml")) else "csv"
        self._tm_export_id += 1
        req_id = self._tm_export_id
        self.translationMemoryExportRequested.emit(
            req_id, dest, str(kind),
            str(self.translation_memory.path))

    @Slot(int, bool, str, object)
    def _on_tm_import_ready(self, request_id: int, ok: bool,
                            message: str, stats) -> None:
        if self._shutdown_done or request_id != self._tm_import_id:
            return
        self._refresh_tm_ui()
        self.toastRequested.emit(str(message or (
            tr("Translation memory imported", 'AppController') if ok else tr("Translation memory import failed", 'AppController'))))

    @Slot(int, bool, str, object)
    def _on_tm_export_ready(self, request_id: int, ok: bool,
                            message: str, stats) -> None:
        if self._shutdown_done or request_id != self._tm_export_id:
            return
        self.toastRequested.emit(str(message or (
            tr("Translation memory exported", 'AppController') if ok else tr("Translation memory export failed", 'AppController'))))

    @Slot(int, object)
    def _on_tm_stats_ready(self, request_id: int, stats) -> None:
        if self._shutdown_done or request_id != self._tm_stats_id:
            return
        self._refresh_tm_ui()

    @Slot()
    def importTranslationMemoryDialog(self) -> None:
        try:
            from PySide6.QtWidgets import QFileDialog
            path, _selected = QFileDialog.getOpenFileName(
                None, "Import translation memory",
                str(Path.home()),
                "Translation memory (*.csv *.tmx *.xml);;CSV (*.csv);;TMX (*.tmx *.xml);;All (*)")
        except Exception as exc:
            self.toastRequested.emit(tr('Import dialog failed: {arg0}', 'AppController').format(arg0=(exc)))
            return
        if not path:
            return
        low = path.lower()
        kind = "tmx" if low.endswith((".tmx", ".xml")) else (
            "csv" if low.endswith(".csv") else "auto")
        self.importTranslationMemory(path, kind)

    @Slot()
    def exportTranslationMemoryDialog(self) -> None:
        try:
            from PySide6.QtWidgets import QFileDialog
            path, selected = QFileDialog.getSaveFileName(
                None, "Export translation memory",
                str(Path.home() / "crescent-memory.csv"),
                "CSV (*.csv);;TMX (*.tmx *.xml)")
        except Exception as exc:
            self.toastRequested.emit(tr('Export dialog failed: {arg0}', 'AppController').format(arg0=(exc)))
            return
        if not path:
            return
        low = path.lower()
        kind = "tmx" if (low.endswith((".tmx", ".xml"))
                         or "TMX" in str(selected or "").upper()) else "csv"
        if kind == "tmx" and not low.endswith((".tmx", ".xml")):
            path += ".tmx"
        elif kind == "csv" and not low.endswith(".csv"):
            path += ".csv"
        self.exportTranslationMemory(path, kind)

    @Property("QVariantMap", notify=translationMemoryChanged)
    def translationMemoryStats(self) -> dict:
        try:
            return self.translation_memory.stats()
        except Exception:
            return {"entries": 0, "count": 0, "lookups": 0,
                    "hits": 0, "misses": 0}

    # -- misc ----------------------------------------------------------
    @Slot(str)
    def copyText(self, text: str) -> None:
        payload = text or ""
        self._ignore_clipboard_text(payload)
        try:
            QGuiApplication.clipboard().setText(payload)
            self.toastRequested.emit(tr("Copied", 'AppController'))
        except Exception:
            pass
        # Best-effort Wayland-native copy too (Qt clipboard can miss on wlr).
        # The helper spawns wl-copy/xclip; never block the GUI thread on it.
        try:
            from ..textio.clipboard import write_clipboard
        except Exception:
            return

        def _native_copy() -> None:
            try:
                write_clipboard(payload)
            except Exception:
                pass

        try:
            Thread(target=_native_copy,
                   name="crescent-clipboard-write", daemon=True).start()
        except Exception:
            _native_copy()

    @Slot()
    def compareAllProviders(self) -> None:
        """Luna simultaneous display: run every enabled engine on last src."""
        text = (self._last_src or "").strip()
        if not text:
            self.toastRequested.emit(tr("Nothing to compare yet — translate something first", 'AppController'))
            return
        if self._busy:
            self.toastRequested.emit(tr("Busy — try again in a moment", 'AppController'))
            return
        dst = (self.cfg.dst_for(self.profile) or "").strip()
        if not dst:
            self.toastRequested.emit(
                tr("No target language set — select a target language in the header or Settings → Translation", 'AppController')
            )
            return
        src, _ = self.cfg.resolve_src_lang(self.profile, text)
        if not src:
            self.toastRequested.emit(
                tr("No source language set — select a source language or enable Auto-detect", 'AppController')
            )
            return
        # All foreground jobs share one id sequence, including the worker's
        # failed signal, so late compare failures cannot finish a text job.
        self._request_id += 1
        self._compare_id = self._request_id
        self._busy = True
        self._stage = "translate"
        self.stateChanged.emit()
        self.compareRequested.emit(self._compare_id, text, src, dst, list(self._context))

    # -- Quick translate panel ------------------------------------------
    def _set_quick_error(self, message: str, *, toast: bool = False) -> None:
        self._quick_error = str(message or "")
        if self._quick_job_id is None:
            self._quick_status = tr("Failed", 'AppController') if self._quick_error else ""
        self.stateChanged.emit()
        if toast and self._quick_error:
            self.toastRequested.emit(self._quick_error)

    def _reset_quick_translate_view(self, *, clear_result: bool = True) -> None:
        self._quick_error = ""
        self._quick_status = ""
        self._quick_message = ""
        self._quick_progress = _empty_quick_progress()
        if clear_result:
            self._quick_src = ""
            self._quick_dst = ""
            self._quick_provider = ""
            self._quick_kind = ""
            self._quick_job_path = ""

    def _quick_initial_status(self, job: dict) -> str:
        kind = str(job.get("kind") or "")
        if kind == "image":
            return tr("Recognizing image…", "AppController")
        if "path" in job:
            name = Path(str(job.get("path") or "")).name or "file"
            return tr("Translating {name}…", "AppController").format(name=name)
        if str(job.get("engine") or "") == "clipboard":
            return tr("Translating clipboard…", "AppController")
        return tr("Translating text…", "AppController")

    def _cancel_quick_job(self) -> bool:
        job_id = self._quick_job_id
        if job_id is None:
            return False
        self._quick_job_id = None
        if job_id == self._request_id:
            if self._input_cancel is not None:
                self._input_cancel.set()
                self._input_cancel = None
            self._request_id += 1
            self._busy = False
            self._stage = "idle"
            self._quick_progress = _empty_quick_progress("cancelled")
            self._quick_status = tr("Cancelled", 'AppController')
            self._quick_error = ""
            return True
        return False

    @Slot()
    def openQuickTranslate(self) -> None:
        if self._shutdown_done:
            return
        self._quick_translate_visible = True
        if self._quick_job_id is None and not self._quick_error:
            self._quick_status = ""
        self.stateChanged.emit()

    @Slot()
    def closeQuickTranslate(self) -> None:
        if self._shutdown_done:
            self._quick_translate_visible = False
            return
        self._quick_translate_visible = False
        if self._quick_job_id is not None:
            self._cancel_quick_job()
            try:
                self._maybe_pending()
            except Exception:
                pass
        self._reset_quick_translate_view()
        self.stateChanged.emit()

    @Slot()
    def cancelQuickTranslate(self) -> None:
        if self._shutdown_done:
            return
        if self._cancel_quick_job():
            self._maybe_pending()
            self.stateChanged.emit()

    @Slot()
    def clearQuickTranslateResult(self) -> None:
        if self._shutdown_done:
            return
        self._quick_src = ""
        self._quick_dst = ""
        self._quick_provider = ""
        self._quick_message = ""
        self._quick_error = ""
        if self._quick_job_id is None:
            self._quick_status = ""
            self._quick_progress = _empty_quick_progress()
        self.stateChanged.emit()

    @Slot()
    def clearQuickTranslateError(self) -> None:
        if self._shutdown_done or not self._quick_error:
            return
        self._quick_error = ""
        if self._quick_job_id is None and self._quick_status in (
                "Failed", tr("Failed", "AppController")):
            self._quick_status = ""
        self.stateChanged.emit()

    def _clipboard_text(self) -> str:
        # Prefer Qt's own clipboard first on real sessions: it is an in-process
        # read on the GUI thread, while read_clipboard() may spawn
        # wl-paste/xclip. Headless tests always exercise the helper path.
        if not self.headless:
            try:
                clip = QGuiApplication.clipboard()
                if clip is not None:
                    text = (clip.text() or "").strip()
                    if text:
                        return text
            except Exception:
                pass
        try:
            from ..textio.clipboard import read_clipboard
            return (read_clipboard() or "").strip()
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc

    @Slot(result=str)
    def loadQuickTranslateClipboard(self) -> str:
        """Load clipboard text into the quick-translate input field."""
        if self._shutdown_done:
            return ""
        try:
            text = self._clipboard_text()
        except Exception as exc:
            self._set_quick_error(tr('Clipboard read failed: {arg0}', 'AppController').format(arg0=(exc)))
            return ""
        if not text:
            self._set_quick_error(tr("Clipboard is empty", 'AppController'))
            return ""
        if self._quick_error:
            self._quick_error = ""
            self.stateChanged.emit()
        return text

    @Slot(str)
    def quickTranslateText(self, text: str) -> None:
        if self._shutdown_done:
            return
        clean = (text or "").strip()
        if not clean:
            self._set_quick_error(tr("Enter some text to translate", 'AppController'))
            return
        self._queue_input({"text": clean, "engine": "text"}, quick=True)

    @Slot()
    def quickTranslateClipboard(self) -> None:
        if self._shutdown_done:
            return
        try:
            text = self._clipboard_text()
        except Exception as exc:
            self._set_quick_error(tr('Clipboard read failed: {arg0}', 'AppController').format(arg0=(exc)), toast=True)
            return
        if not text:
            self._set_quick_error(tr("Clipboard is empty", 'AppController'))
            return
        self._queue_input(
            {"text": text, "engine": "clipboard"}, quick=True)

    @Slot(str)
    def quickTranslateImage(self, path: str) -> None:
        if self._shutdown_done or not path:
            return
        self._queue_oneshot(
            {"kind": "image", "image_path": str(path)}, quick=True)

    @Slot(str)
    def quickTranslateFile(self, path: str) -> None:
        if self._shutdown_done or not path:
            return
        if is_image_path(path):
            self.quickTranslateImage(path)
            return
        self._queue_input({"path": str(path)}, quick=True)

    @Slot()
    def quickTranslateFileDialog(self) -> None:
        try:
            from PySide6.QtWidgets import QFileDialog
            images = " ".join(f"*{ext}" for ext in IMAGE_EXTENSIONS)
            texts = " ".join(f"*{ext}" for ext in FILE_TRANSLATION_EXTENSIONS)
            path, _ = QFileDialog.getOpenFileName(
                None, "Translate file or image",
                str(Path.home()),
                f"Text or images ({texts} {images});;"
                f"Images ({images});;Text ({texts});;All (*)")
        except Exception as exc:
            self._set_quick_error(tr('File dialog failed: {arg0}', 'AppController').format(arg0=(exc)), toast=True)
            return
        if path:
            self.quickTranslateFile(path)

    @Slot()
    def quickTranslateImageDialog(self) -> None:
        try:
            from PySide6.QtWidgets import QFileDialog
            images = " ".join(f"*{ext}" for ext in IMAGE_EXTENSIONS)
            path, _ = QFileDialog.getOpenFileName(
                None, "Translate image", str(Path.home()),
                f"Images ({images});;All (*)")
        except Exception as exc:
            self._set_quick_error(tr('File dialog failed: {arg0}', 'AppController').format(arg0=(exc)), toast=True)
            return
        if path:
            self.quickTranslateImage(path)

    def _local_file_paths(self, urls) -> list[str]:
        if isinstance(urls, (str, QUrl)):
            urls = [urls]
        paths: list[str] = []
        for u in (urls or []):
            try:
                if (isinstance(u, QUrl)
                        or (hasattr(u, "toLocalFile")
                            and callable(u.toLocalFile))):
                    p = u.toLocalFile()
                else:
                    s = str(u)
                    p = QUrl(s).toLocalFile() if s.startswith("file:") else s
            except Exception:
                p = ""
            if p and Path(p).is_file():
                paths.append(p)
        return paths

    @Slot(object)
    def quickTranslateDroppedUrls(self, urls) -> None:
        if self._shutdown_done:
            return
        paths = self._local_file_paths(urls)
        if not paths:
            self._set_quick_error(
                tr("Drop an image file or subtitle/text file", 'AppController'), toast=True)
            return
        path = paths[0]
        if is_image_path(path):
            self.quickTranslateImage(path)
        elif path.lower().endswith(FILE_TRANSLATION_EXTENSIONS):
            self.quickTranslateFile(path)
        else:
            self._set_quick_error(
                tr("Drop an image file or subtitle/text file", 'AppController'), toast=True)

    @Slot()
    def readClipboard(self) -> None:
        """One-shot clipboard source (Luna clipboard mode)."""
        try:
            text = self._clipboard_text()
        except Exception as e:
            self.toastRequested.emit(tr('Clipboard read failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not text:
            self.toastRequested.emit(tr("Clipboard is empty", 'AppController'))
            return
        self._translate_text(text, engine="clipboard")

    @Slot()
    def translateFileDialog(self) -> None:
        try:
            from PySide6.QtWidgets import QFileDialog
            images = " ".join(f"*{ext}" for ext in IMAGE_EXTENSIONS)
            texts = " ".join(f"*{ext}" for ext in FILE_TRANSLATION_EXTENSIONS)
            path, _ = QFileDialog.getOpenFileName(
                None, "Translate file or image",
                str(Path.home()),
                f"Text or images ({texts} {images});;Images ({images});;"
                f"Text ({texts});;All (*)")
        except Exception as e:
            self.toastRequested.emit(tr('File dialog failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not path:
            return
        self.translateFile(path)

    @Slot()
    def translateImageDialog(self) -> None:
        """Open one image file for one-shot OCR + translation."""
        try:
            from PySide6.QtWidgets import QFileDialog
            images = " ".join(f"*{ext}" for ext in IMAGE_EXTENSIONS)
            path, _ = QFileDialog.getOpenFileName(
                None, "Translate image", str(Path.home()),
                f"Images ({images});;All (*)")
        except Exception as e:
            self.toastRequested.emit(tr('File dialog failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if path:
            self.translateImage(path)

    @Slot(str)
    def translateImage(self, path: str) -> None:
        """Queue a one-shot OCR+translation job for an image file."""
        if path:
            self._queue_oneshot({"kind": "image", "image_path": str(path)})

    @Slot(str)
    def translateFile(self, path: str) -> None:
        """Queue batch translation; image files route to one-shot OCR."""
        if not path:
            return
        if is_image_path(path):
            self.translateImage(path)
        else:
            self._queue_input({"path": path})

    @Slot(object)
    def translateRegion(self, rect) -> None:
        """One-shot OCR+translation for a temporary screen rectangle."""
        if self._shutdown_done:
            return
        if self._busy:
            self.toastRequested.emit(tr("Busy — try again in a moment", 'AppController'))
            return
        try:
            x, y, w, h = (int(v) for v in rect)
        except Exception:
            return
        if w <= 10 or h <= 10:
            return
        window_local = bool(self.portalPinned and self._portal_source() == "window")
        portal_frame = self._live_portal_frame() if self.portalPinned else None
        self._queue_oneshot({
            "kind": "region",
            "rect": [x, y, w, h],
            "window_local": window_local,
            "portal_frame": portal_frame,
        })

    @Slot()
    def translateScreenRegion(self) -> None:
        """Alias for the temporary screen-rectangle picker action."""
        self.translateRegionDialog()

    @Slot()
    def translateRegionDialog(self) -> None:
        """Pick a temporary screen (or pinned-window) rectangle and OCR it."""
        if self._shutdown_done:
            return
        if self._busy:
            self.toastRequested.emit(tr("Busy — try again in a moment", 'AppController'))
            return
        window_local = bool(self.portalPinned and self._portal_source() == "window")
        portal_frame = None
        try:
            from .selector import RegionDialog
            if window_local:
                portal_frame = self._live_portal_frame()
                svc = CaptureService(self._wayland)
                svc.backend = (self.cfg.capture_backend or "auto").strip().lower()
                full = svc.grab_full(portal_frame)
                if full is None:
                    self.toastRequested.emit(
                        tr("No window frame yet — wait a second and retry", 'AppController'))
                    return
                rect = RegionDialog().pick_from_image(full.png)
            else:
                rect = RegionDialog().pick()
                if rect and self.portalPinned:
                    portal_frame = self._live_portal_frame()
        except Exception as e:
            self.toastRequested.emit(tr('Region picker failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not rect:
            return
        try:
            x, y, w, h = (int(v) for v in rect)
        except Exception:
            return
        if w <= 10 or h <= 10:
            return
        self._queue_oneshot({
            "kind": "region",
            "rect": [x, y, w, h],
            "window_local": window_local,
            "portal_frame": portal_frame,
        })

    @Slot(object)
    def handleDroppedUrls(self, urls) -> None:
        """Route dropped local image/text files (QML DropArea urls)."""
        if self._shutdown_done:
            return
        paths = self._local_file_paths(urls)
        if not paths:
            self.toastRequested.emit(tr("Drop an image file or text file", 'AppController'))
            return
        path = paths[0]
        if is_image_path(path):
            self.translateImage(path)
        elif path.lower().endswith(FILE_TRANSLATION_EXTENSIONS):
            self.translateFile(path)
        else:
            self.toastRequested.emit(tr("Drop an image file or text file", 'AppController'))

    def _translate_text(self, text: str, engine: str = "text") -> None:
        """Queue arbitrary text without running capture or OCR."""
        text = (text or "").strip()
        if text:
            self._queue_input({"text": text, "engine": engine})

    def _queue_oneshot(self, job: dict, *, quick: bool = False) -> None:
        self._queue_input(job, stage="ocr", quick=quick)

    def _queue_input(self, job: dict, *, stage: str = "translate",
                     quick: bool = False) -> bool:
        if self._shutdown_done:
            return False
        if self._busy:
            message = tr("Busy — try again in a moment", 'AppController')
            self.toastRequested.emit(message)
            if quick:
                self._quick_error = message
                self.stateChanged.emit()
            return False
        self._input_cancel = InputCancellation()
        job.update(cfg=asdict(self.cfg), profile=asdict(self.profile),
                   context=list(self._context), cancel=self._input_cancel,
                   translation_memory_path=str(self.translation_memory.path))
        self._request_id += 1
        self._busy = True
        self._stage = stage
        if quick:
            self._quick_job_id = self._request_id
            self._quick_job_path = str(
                job.get("path") or job.get("image_path") or "")
            self._quick_kind = str(
                job.get("kind")
                or ("file" if "path" in job else job.get("engine") or "text"))
            self._quick_status = self._quick_initial_status(job)
            self._quick_error = ""
            self._quick_message = ""
            self._quick_src = ""
            self._quick_dst = ""
            self._quick_provider = ""
            self._quick_progress = {
                "completed": 0,
                "total": 0,
                "stage": stage,
                "indeterminate": True,
            }
            job["quick_translate"] = True
        self.stateChanged.emit()
        self.inputRequested.emit(self._request_id, job)
        return True

    @Slot(int, object)
    def _on_input_progress(self, request_id: int, progress) -> None:
        if self._shutdown_done or request_id != self._request_id:
            return
        if self._quick_job_id != request_id or not isinstance(progress, dict):
            return
        try:
            completed = max(0, int(progress.get("completed", 0) or 0))
        except (TypeError, ValueError):
            completed = 0
        try:
            total = max(0, int(progress.get("total", 0) or 0))
        except (TypeError, ValueError):
            total = 0
        stage = str(progress.get("stage") or "translating")
        previous = self._quick_progress or {}
        prev_stage = str(previous.get("stage") or "")
        prev_total = int(previous.get("total", 0) or 0)
        self._quick_progress = {
            "completed": min(completed, total) if total > 0 else completed,
            "total": total,
            "stage": stage,
            "indeterminate": total <= 0,
        }
        if total > 0:
            name = Path(self._quick_job_path).name if self._quick_job_path else ""
            if stage == "done":
                self._quick_status = self._quick_message or tr("Done", "AppController")
            elif stage == "writing":
                self._quick_status = tr("Writing output… {completed}/{total}", "AppController").format(
                    completed=total, total=total)
            else:
                prefix = (tr("Translating {name}", "AppController").format(name=name)
                          if name else tr("Translating", "AppController"))
                self._quick_status = f"{prefix}… {completed}/{total}"
        # Stage transitions and terminal milestones are visible immediately;
        # per-line counter churn is throttled to one trailing update.
        urgent = (completed == 0 or stage != prev_stage
                  or total != prev_total
                  or stage in ("writing", "done", "error"))
        if urgent:
            self._progress_changed.emit_now()
        else:
            self._progress_changed.schedule()

    @Slot(int, object)
    def _on_input_result(self, request_id: int, result) -> None:
        if request_id < 0:
            self._on_onboarding_test_result(request_id, result)
            return
        if self._shutdown_done or request_id != self._request_id:
            return
        self._progress_changed.cancel()
        is_quick = self._quick_job_id == request_id
        self._input_cancel = None
        self._busy = False
        self._stage = "idle"
        if is_quick:
            self._quick_job_id = None
        if not isinstance(result, dict):
            result = {"error": tr("Invalid translation result", "AppController")}
        if result.get("error"):
            message = str(result.get("error") or tr("Translation failed", "AppController"))
            title = result.get("title", tr("Translation failed", "AppController"))
            self._set_error(message)
            self.errorRaised.emit(title, message)
            self.toastRequested.emit(f"{title}: {message}")
            if is_quick:
                self._quick_error = message
                self._quick_status = tr("Failed", 'AppController')
                progress = dict(self._quick_progress)
                progress["stage"] = "error"
                progress["indeterminate"] = False
                self._quick_progress = progress
            self.stateChanged.emit()
        else:
            src = str(result.get("src") or "")
            dst = str(result.get("dst") or "")
            provider = str(result.get("provider") or "")
            engine = str(result.get("engine") or "text")
            extra = {}
            if (result.get("ocr") or "capture_png" in result
                    or "confidence" in result or "boxes" in result):
                extra = {
                    "confidence": result.get("confidence"),
                    "latency_ms": result.get("latency_ms", 0),
                    "boxes": result.get("boxes"),
                    "capture_png": result.get("capture_png", b"") or b"",
                    "capture_width": result.get("capture_width", 0) or 0,
                    "capture_height": result.get("capture_height", 0) or 0,
                }
            if is_quick:
                self._quick_src = src
                self._quick_dst = dst
                self._quick_provider = provider
                self._quick_message = str(result.get("message") or "")
                self._quick_error = ""
                self._quick_status = self._quick_message or tr("Translated", 'AppController')
                progress = dict(self._quick_progress)
                total = int(progress.get("total", 0) or 0)
                progress["stage"] = "done"
                progress["indeterminate"] = False
                if total > 0:
                    progress["completed"] = total
                self._quick_progress = progress
            self._present_text(
                src, dst, provider, engine=engine,
                src_lang=str(result.get("src_lang") or ""),
                dst_lang=str(result.get("dst_lang") or ""), **extra)
            if result.get("message"):
                self.toastRequested.emit(result["message"])
        self._maybe_pending()

    def _publish_translation(
            self, src: str, dst: str, provider: str, *, engine: str = "text",
            src_lang: str = "", dst_lang: str = "", confidence=None,
            latency_ms=None, overlay_fn=None, reused: bool = False,
            partial_errors: list[str] | None = None) -> None:
        """Shared publication path for capture, input, and quick-translate.

        Keeps live display, overlay, history/autosave, TTS auto-read, clipboard
        auto-output, and dialogue context consistent across every source.
        """
        partial = [str(err) for err in (partial_errors or []) if str(err)]
        self._last_partial_errors = partial
        self._last_src = src
        self._last_dst = dst
        self._last_provider = provider
        self._last_conf = 1.0 if confidence is None else float(confidence)
        self._last_latency = max(0, int(latency_ms or 0))
        self._error_text = ""
        try:
            if not src_lang:
                src_lang, _ = self.cfg.resolve_src_lang(self.profile, src)
            if not dst_lang:
                dst_lang = self.cfg.dst_for(self.profile) or self.cfg.dst_lang or ""
        except Exception:
            pass
        self._last_src_lang = src_lang or self._last_src_lang
        if callable(overlay_fn):
            overlay_fn()
        else:
            self._overlay_text(src, dst, provider)
        if self.history_model.add(
                src, dst, provider, engine, latency_ms=self._last_latency,
                src_lang=src_lang, dst_lang=dst_lang):
            self.historyChanged.emit()
            self._history_save_timer.start(2000)
            self._autosave_entry(src, dst, provider)
            self._auto_speak(src, dst)
        self._auto_output(src, dst)
        if not reused:
            self._context.append(src)
            del self._context[:max(0, len(self._context) - max(0, self.cfg.context_lines))]
        if partial:
            message = "Partial translation failed: " + "; ".join(partial)
            self._set_error(message)
            self.toastRequested.emit(message)
        self.translationReady.emit()
        self.stateChanged.emit()

    def _present_text(self, src: str, dst: str, provider: str, engine: str = "text",
                      src_lang: str = "", dst_lang: str = "", *,
                      confidence=None, latency_ms=None, boxes=None,
                      capture_png: bytes = b"", capture_width: int = 0,
                      capture_height: int = 0) -> None:
        if (boxes is not None or capture_png
                or confidence is not None or latency_ms is not None):
            self._ocr_engine = engine or self._ocr_engine
            self._ocr_boxes = []
            score = 1.0 if confidence is None else float(confidence)
            for b in (boxes or []):
                try:
                    if isinstance(b, dict):
                        x, y, w, h = (float(b[k]) for k in ("x", "y", "w", "h"))
                    elif len(b) == 4:
                        x, y, w, h = (float(v) for v in b)
                    else:
                        continue
                    self._ocr_boxes.append(
                        {"x": x, "y": y, "w": w, "h": h,
                         "text": src[:80], "score": score})
                except (TypeError, ValueError, KeyError):
                    continue
            if capture_png:
                self._store_capture_preview(
                    bytes(capture_png), int(capture_width or 0),
                    int(capture_height or 0))
        self._publish_translation(
            src, dst, provider, engine=engine, src_lang=src_lang,
            dst_lang=dst_lang, confidence=confidence, latency_ms=latency_ms)

    def _auto_output(self, src: str, dst: str) -> None:
        """Luna auto-output to clipboard: off/translation/original/both."""
        mode = str(getattr(self.cfg, "clipboard_auto_output", "off") or "off").lower()
        if mode == "off":
            return
        try:
            if mode == "translation":
                payload = dst
            elif mode == "original":
                payload = src
            elif mode == "both":
                payload = f"{src}\n{dst}"
            else:
                return
            self._ignore_clipboard_text(payload)
            QGuiApplication.clipboard().setText(payload)
        except Exception:
            pass

    def _autosave_entry(self, src: str, dst: str, provider: str) -> None:
        """Append to cache/history/YYYY-MM-DD.txt when history_autosave is on."""
        if not bool(getattr(self.cfg, "history_autosave", True)):
            return
        directory = config_dir() / "history"
        stamp = time.strftime("%H:%M:%S")
        day = time.strftime("%Y-%m-%d")
        line = f"[{stamp}] [{provider}]\n{src}\n{dst}\n\n"
        lock = self._autosave_lock

        def _append() -> None:
            try:
                with lock:
                    directory.mkdir(parents=True, exist_ok=True)
                    with (directory / f"{day}.txt").open(
                            "a", encoding="utf-8") as f:
                        f.write(line)
            except Exception:
                pass

        try:
            Thread(target=_append, name="crescent-autosave",
                   daemon=True).start()
        except Exception:
            _append()

    def _auto_speak(self, src: str, dst: str) -> None:
        """Luna TTS auto-read: decoupled from history_autosave."""
        try:
            if not bool(getattr(self.cfg, "tts_auto_read", False)):
                return
            target = str(getattr(self.cfg, "tts_target", "translation") or "translation").lower()
            text = src if target == "source" else dst
            if text:
                self.speakText(text)
        except Exception as exc:
            message = tr('Auto-read failed: {arg0}', 'AppController').format(arg0=(str(exc).strip() or type(exc).__name__))
            self._tts_error = message
            self.ttsChanged.emit()
            self.toastRequested.emit(message)

    # -- multi-region / per-game --------------------------------------
    @Slot()
    def addExtraRegion(self) -> None:
        window_local = self.portalPinned and self._portal_source() == "window"
        if self.profile.region.valid() and bool(self.profile.region_window_local) != bool(window_local):
            self.toastRequested.emit(
                tr("Extra regions must match the main region's coordinate space — pick the main region again first", 'AppController'))
            return
        try:
            from .selector import RegionDialog
            if window_local:
                svc = CaptureService(self._wayland)
                svc.backend = (self.cfg.capture_backend or "auto").strip().lower()
                full = svc.grab_full(self._live_portal_frame())
                if full is None:
                    self.toastRequested.emit(tr("No window frame yet — wait a second and retry", 'AppController'))
                    return
                rect = RegionDialog().pick_from_image(full.png)
            else:
                rect = RegionDialog().pick()
        except Exception as e:
            self.toastRequested.emit(tr('Region picker failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not rect:
            return
        x, y, w, h = rect
        if w <= 10 or h <= 10:
            return
        if not self.profile.region.valid():
            self.profile.region_window_local = bool(window_local)
        regs = list(getattr(self.profile, "extra_regions", None) or [])
        regs.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})
        self.profile.extra_regions = regs[:8]
        self.profile.save()
        self._configure_worker()
        self._apply_overlay()
        self.toastRequested.emit(tr('Added region {arg0} — polling {arg1} regions', 'AppController').format(arg0=(len(regs)), arg1=(1 + len(regs))))
        self.stateChanged.emit()

    @Slot()
    def clearExtraRegions(self) -> None:
        self.profile.extra_regions = []
        self.profile.save()
        self._configure_worker()
        self._apply_overlay()
        self.toastRequested.emit(tr("Extra regions cleared", 'AppController'))
        self.stateChanged.emit()

    @Slot(str)
    def setInputMode(self, mode: str) -> None:
        val = (mode or "ocr").strip().lower()
        if val not in ("ocr", "hook", "clipboard"):
            val = "ocr"
        self.profile.input_mode = val
        self.profile.save()
        self._profile_editor.commitField("input_mode", val)
        self._sync_poll_interval()
        if self._running:
            if val == "clipboard":
                self._start_clipboard_watch()
            else:
                self._stop_clipboard_watch()
        labels = {
            "ocr": tr("Input mode: OCR", "AppController"),
            "hook": tr("Input mode: Text Hook", "AppController"),
            "clipboard": tr("Input mode: Clipboard Watch", "AppController"),
        }
        self.toastRequested.emit(labels[val])
        self.stateChanged.emit()

    def _start_clipboard_watch(self) -> None:
        if self._clipboard_watcher is not None and self._clipboard_watcher.status.attached:
            return
        try:
            from ..hook.passive import ClipboardWatchBackend
            watcher = ClipboardWatchBackend(poll_ms=200)
            ctrl = self

            def _on_clip(event) -> None:
                from PySide6.QtCore import Q_ARG, QMetaObject, Qt
                txt = (getattr(event, "text", "") or "").strip()
                if not txt:
                    return
                if QThread.currentThread() == ctrl.thread():
                    ctrl._on_clipboard_line(txt)
                else:
                    QMetaObject.invokeMethod(
                        ctrl, "_on_clipboard_line", Qt.ConnectionType.QueuedConnection,
                        Q_ARG(str, txt),
                    )

            watcher.attach("clipboard", _on_clip)
            self._clipboard_watcher = watcher
        except Exception as e:
            self.toastRequested.emit(tr('Clipboard watch failed: {arg0}', 'AppController').format(arg0=(e)))

    def _stop_clipboard_watch(self) -> None:
        w, self._clipboard_watcher = self._clipboard_watcher, None
        if w is not None:
            try:
                w.detach()
            except Exception:
                pass

    def _ignore_clipboard_text(self, text: str) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        if self._clipboard_watcher is not None:
            try:
                self._clipboard_watcher.ignore_text(clean)
            except Exception:
                pass
        if self._hook is not None:
            be = getattr(self._hook, "backend", None)
            ign = getattr(be, "ignore_text", None)
            if callable(ign):
                try:
                    ign(clean)
                except Exception:
                    pass

    @Slot(str)
    def _on_clipboard_line(self, text: str) -> None:
        if self._shutdown_done or not self._running:
            return
        clean = (text or "").strip()
        if not clean or clean == self._hook_last_translated:
            return
        if self._busy:
            self._pending_hook_text = clean
            self._pending_hook_engine = "clipboard"
            return
        self._hook_last_translated = clean
        self._translate_text(clean, engine="clipboard")

    @Slot(str, str, str)
    def saveGameInfo(self, exe: str, notes: str, hooks: str) -> None:
        self.profile.game_exe = (exe or "").strip()
        self.profile.game_notes = (notes or "").strip()
        codes = [h.strip() for h in (hooks or "").splitlines() if h.strip()][:32]
        self.profile.hook_codes = codes
        self.profile.save()
        self.toastRequested.emit(tr("Game info saved", 'AppController'))
        self.stateChanged.emit()

    # -- hooks (native + Wine/Proton) -------------------------------------
    def _ensure_hook_manager(self, backend=None):
        from ..hook.manager import HookManager
        flush_ms = self.cfg.hook_flush_ms_for(self.profile)
        if self._hook is None:
            self._hook = HookManager(backend=backend, flush_ms=flush_ms)
        else:
            if backend is not None and self._hook.backend is not backend:
                try:
                    self._hook.stop()
                except Exception:
                    pass
                self._hook = HookManager(backend=backend, flush_ms=flush_ms)
            else:
                self._hook.set_flush_ms(flush_ms)
        ctrl = self

        def _on_line(_thread, text: str) -> None:
            from PySide6.QtCore import Q_ARG, QMetaObject, Qt
            if QThread.currentThread() == ctrl.thread():
                ctrl._on_hook_line(text)
            else:
                QMetaObject.invokeMethod(
                    ctrl, "_on_hook_line", Qt.ConnectionType.QueuedConnection,
                    Q_ARG(str, text),
                )

        def _on_threads() -> None:
            from PySide6.QtCore import QMetaObject, Qt
            if QThread.currentThread() == ctrl.thread():
                ctrl._sync_hook_threads()
            else:
                QMetaObject.invokeMethod(
                    ctrl, "_sync_hook_threads", Qt.ConnectionType.QueuedConnection,
                )

        self._hook.set_callbacks(on_line=_on_line, on_threads_changed=_on_threads)
        if getattr(self.cfg, "hook_auto_reselect", True):
            self._hook.set_saved_signatures(getattr(self.profile, "hook_selected_threads", None) or [])
        return self._hook

    @Slot(str)
    def _on_hook_line(self, text: str) -> None:
        if self._shutdown_done:
            return
        clean = (text or "").strip()
        if not clean:
            return
        self._hook_last = clean
        if not self._running:
            return
        if clean == self._hook_last_translated:
            return
        if self._busy:
            self._pending_hook_text = clean
            self._pending_hook_engine = "hook"
            return
        self._hook_last_translated = clean
        self._translate_text(clean, engine="hook")

    @Slot()
    def _sync_hook_threads(self) -> None:
        if self._shutdown_done or self._hook is None:
            return
        self._hook_threads_model.sync(self._hook.threads())
        self.stateChanged.emit()

    @Slot()
    def refreshHookProcesses(self) -> None:
        """Scan running processes off the GUI thread (guarded latest-wins)."""
        if self._shutdown_done:
            return
        try:
            from ..hook.wine_env import list_processes
        except Exception as exc:
            self._hook_processes = []
            self.toastRequested.emit(
                tr('Process list failed: {arg0}', 'AppController').format(
                    arg0=(exc,)))
            self.stateChanged.emit()
            return
        self._hook_processes_token += 1
        token = self._hook_processes_token
        self._hook_processes_busy = True
        self.stateChanged.emit()

        def _scan() -> list[dict]:
            return _hook_process_rows(list_processes())

        def _done(rows) -> None:
            self._hook_processes_busy = False
            self._hook_processes = list(rows or [])
            if not self._hook_processes:
                self.toastRequested.emit(
                    tr("No attachable processes found", 'AppController'))
            self.stateChanged.emit()

        def _error(message) -> None:
            self._hook_processes_busy = False
            self._hook_processes = []
            self.toastRequested.emit(
                tr('Process list failed: {arg0}', 'AppController').format(
                    arg0=(message,)))
            self.stateChanged.emit()

        self._run_background(
            "hook_processes", _scan,
            on_ok=_done, on_error=_error,
            guard=lambda: token == self._hook_processes_token,
            name="crescent-hook-processes")

    @Property(bool, notify=stateChanged)
    def hookProcessesBusy(self) -> bool:
        return bool(self._hook_processes_busy)

    @Slot()
    def refreshHookSetup(self) -> None:
        """Revalidate LunaHook/Textractor files and refresh guidance."""
        if self._shutdown_done:
            return
        self._refresh_capabilities()
        self.stateChanged.emit()

    @Slot()
    def installBundledHookBridge(self) -> None:
        """Copy bundled crescent-lunabridge{32,64}.exe into the user engine dir."""
        custom = str(getattr(self.cfg, "hook_lunahook_dir", "") or "").strip()
        try:
            from ..hook.setup import install_bundled_bridge, user_engine_root
        except Exception as exc:
            self.toastRequested.emit(
                tr('Bridge install failed: {arg0}', 'AppController').format(
                    arg0=(exc,)))
            return

        def _install() -> tuple[list[str], str]:
            dest = Path(custom).expanduser() if custom else user_engine_root("lunahook")
            copied = install_bundled_bridge(dest)
            return list(copied or []), str(dest)

        def _done(result) -> None:
            copied, dest = result
            if copied:
                self.toastRequested.emit(
                    tr('Installed bundled bridge ({arg0} file(s)) in {arg1}', 'AppController').format(
                        arg0=(len(copied)), arg1=(dest)))
            else:
                self.toastRequested.emit(
                    tr("No bundled bridge files found to install", 'AppController'))
            self._refresh_capabilities()
            self.stateChanged.emit()

        def _error(message) -> None:
            self.toastRequested.emit(
                tr('Bridge install failed: {arg0}', 'AppController').format(
                    arg0=(message,)))
            self._refresh_capabilities()
            self.stateChanged.emit()

        self._run_background(
            "install_hook_bridge", _install, on_ok=_done, on_error=_error,
            name="crescent-hook-bridge")

    def _apply_profile_watch_timer(self) -> None:
        enabled = bool(getattr(self.cfg, "profile_auto_switch", True))
        if self.headless or self._shutdown_done or not enabled:
            self._profile_watch_timer.stop()
            return
        if not self._profile_watch_timer.isActive():
            self._profile_watch_timer.start()

    @Slot(bool)
    def setProfileAutoSwitch(self, enabled: bool) -> None:
        val = bool(enabled)
        if bool(getattr(self.cfg, "profile_auto_switch", True)) == val:
            return
        self.cfg.profile_auto_switch = val
        try:
            self.cfg.save()
        except Exception:
            pass
        try:
            self._settings.refresh()
        except Exception:
            pass
        self._profile_autoswitch_last_sig = None
        self._apply_profile_watch_timer()
        self.toastRequested.emit(
            tr("Profile auto-switch enabled", 'AppController') if val
            else tr("Profile auto-switch disabled", 'AppController'))
        self.stateChanged.emit()

    def _ordered_profiles_for_autoswitch(self) -> list[tuple[str, str]]:
        try:
            available = list(Profile.list_names())
        except Exception:
            available = []
        ordered: list[str] = []
        for name in list(getattr(self.cfg, "profile_order", None) or []) + available:
            name_s = str(name or "").strip()
            if name_s and name_s not in ordered and name_s in available:
                ordered.append(name_s)
        out: list[tuple[str, str]] = []
        for name in ordered:
            try:
                profile = Profile.load(name)
            except Exception:
                continue
            exe = str(getattr(profile, "game_exe", "") or "").strip()
            if exe:
                out.append((name, exe))
        return out

    def _apply_profile_autoswitch(self, processes) -> str | None:
        """Apply one auto-switch decision to a process snapshot."""
        if self._shutdown_done:
            return None
        if not bool(getattr(self.cfg, "profile_auto_switch", True)):
            return None
        try:
            from ..autoswitch import match_profiles
            mapping = self._ordered_profiles_for_autoswitch()
            if not mapping:
                self._profile_autoswitch_last_sig = None
                return None
            matches = match_profiles(mapping, processes)
            if not matches:
                self._profile_autoswitch_last_sig = None
                return None
            active = self.profile.name
            active_match = next(
                (m for m in matches if m.profile == active), None)
            if active_match is not None:
                self._profile_autoswitch_last_sig = active_match.signature
                return None
            target = matches[0]
            # Never discard unsaved edits in the profile editor.
            if self._profile_editor.dirty:
                return None
            if target.signature == self._profile_autoswitch_last_sig:
                return None
            self._profile_autoswitch_last_sig = target.signature
            self._profile_autoswitch_internal = True
            try:
                self.switchProfile(target.profile)
            finally:
                self._profile_autoswitch_internal = False
            names = ", ".join(target.process_names) or "running process"
            self.toastRequested.emit(
                tr('Auto-switched profile: {arg0} ({arg1})', 'AppController').format(arg0=(target.profile), arg1=(names)))
            return target.profile
        except Exception:
            return None

    def _trigger_profile_autoswitch(self) -> None:
        """Kick off a background process scan for profile auto-switch."""
        if self._shutdown_done or self.headless:
            return
        if not bool(getattr(self.cfg, "profile_auto_switch", True)):
            return
        if self._profile_autoswitch_busy:
            return
        self._profile_autoswitch_busy = True
        self._profile_autoswitch_seq += 1
        seq = self._profile_autoswitch_seq
        ctrl = self

        def _scan():
            try:
                from ..hook.wine_env import list_processes
                procs = list_processes()[:200]
            except Exception:
                procs = []
            if ctrl._shutdown_done or seq != ctrl._profile_autoswitch_seq:
                return
            try:
                ctrl._profileWatchReady.emit(seq, procs)
            except Exception:
                pass

        Thread(target=_scan, name="crescent-profile-autoswitch",
               daemon=True).start()

    @Slot(int, object)
    def _on_profile_autoswitch_result(self, seq: int, processes) -> None:
        self._profile_autoswitch_busy = False
        if self._shutdown_done or seq != self._profile_autoswitch_seq:
            return
        self._apply_profile_autoswitch(processes)

    @Slot()
    def hookListenPreload(self) -> None:
        """Start the LD_PRELOAD Unix-socket listener for --launch-hook games."""
        try:
            from ..hook.preload_backend import PreloadSocketBackend
            if self._hook is not None and self.hookAttached and self.hookBackendActive == "ldpreload":
                return
            be = PreloadSocketBackend()
            mgr = self._ensure_hook_manager(backend=be)
            mgr.start("LD_PRELOAD")
            self._sync_hook_threads()
            self.toastRequested.emit(tr("Hook listener ready for --launch-hook games", 'AppController'))
        except Exception as e:
            self.toastRequested.emit(tr('Preload listener failed: {arg0}', 'AppController').format(arg0=(e)))
        self.stateChanged.emit()

    @Slot(str)
    def hookAttach(self, target: str) -> None:
        self._attach_hook(target, "")

    @Slot(str, str)
    def hookAttachWithBackend(self, target: str, backend_name: str) -> None:
        self._attach_hook(target, backend_name)

    def _attach_hook(self, target: str, backend_name: str) -> None:
        try:
            from ..hook.manager import HookManager
            t = (target or "").strip()
            arg: int | str = int(t) if t.isdigit() else t
            chosen = (backend_name or "").strip().lower() or self.cfg.hook_backend_for(self.profile)
            backend = HookManager.select_backend(
                arg,
                backend_name=chosen,
                cfg=self.cfg,
                wine_prefix=str(getattr(self.profile, "wine_prefix", "") or ""),
            )
            mgr = self._ensure_hook_manager(backend=backend)
            st = mgr.start(arg)
            if self.profile.hook_codes:
                mgr.apply_hook_codes(self.profile.hook_codes)
            self._sync_hook_threads()
            if self._running and self._use_hook_only() and getattr(backend, "name", "") == "procmem":
                self._timer.start(self.cfg.fast_tick_for(self.profile))
            self.toastRequested.emit(tr('Hook attached: {arg0}', 'AppController').format(arg0=(st.process or st.pid or target)))
        except Exception as e:
            self.toastRequested.emit(tr('Hook attach failed: {arg0}', 'AppController').format(arg0=(e)))
        self.stateChanged.emit()

    @Slot()
    def hookDetach(self) -> None:
        try:
            self._hook_poll_gen += 1
            self._hook_poll_busy = False
            if self._hook is not None:
                self._hook.stop()
            self._hook_threads_model.clear()
            self._hook_search_results = []
            self._pending_hook_text = None
            self._hook_last_translated = ""
            self.toastRequested.emit(tr("Hook detached", 'AppController'))
        except Exception as e:
            self.toastRequested.emit(tr('Hook detach failed: {arg0}', 'AppController').format(arg0=(e)))
        self.stateChanged.emit()

    @Slot(str, bool)
    def selectHookThread(self, thread_id: str, multi: bool) -> None:
        if self._hook is None:
            return
        threads = self._hook.select_thread(thread_id, multi=bool(multi))
        self._hook_threads_model.sync(threads)
        self.stateChanged.emit()

    @Slot()
    def saveSelectedHookThreads(self) -> None:
        if self._hook is None:
            self.toastRequested.emit(tr("Attach a hook first", 'AppController'))
            return
        sigs = self._hook.selected_signatures()
        self.profile.hook_selected_threads = sigs
        self.profile.save()
        self.toastRequested.emit(
            tr('Saved {arg0} thread signature{arg1} to profile', 'AppController').format(arg0=(len(sigs)), arg1=('s' if len(sigs) != 1 else '')))
        self.stateChanged.emit()

    @Slot(str)
    def addHookCode(self, code: str) -> None:
        from ..hook.hcode import validate_hook_code
        clean = (code or "").strip()
        ok, err = validate_hook_code(clean)
        if not ok:
            self.toastRequested.emit(tr('Invalid hook code: {arg0}', 'AppController').format(arg0=(err)))
            return
        codes = list(self.profile.hook_codes or [])
        if clean not in codes:
            codes.append(clean)
            self.profile.hook_codes = codes[:32]
            self.profile.save()
        if self._hook is not None and self.hookAttached:
            try:
                inserted = self._hook.insert_hook_code(clean)
                self.toastRequested.emit(
                    tr('Hook code applied: {arg0}', 'AppController').format(arg0=(clean)) if inserted
                    else tr('Saved hook code (live insert unsupported on {arg0})', 'AppController').format(arg0=(self.hookBackendActive)))
            except Exception as e:
                self.toastRequested.emit(tr('Hook code failed: {arg0}', 'AppController').format(arg0=(e)))
        else:
            self.toastRequested.emit(tr('Saved hook code: {arg0}', 'AppController').format(arg0=(clean)))
        self.stateChanged.emit()

    @Slot(str)
    def searchHookText(self, query: str) -> None:
        q = (query or "").strip()
        if not q:
            self.toastRequested.emit(tr("Enter text visible on screen to search", 'AppController'))
            return
        if self._hook is None or not self.hookAttached:
            self.toastRequested.emit(tr("Attach to a process before searching hooks", 'AppController'))
            return
        mgr = self._hook
        ctrl = self

        def _run():
            try:
                hits = mgr.search_hooks(q)
            except Exception:
                hits = []
            if not ctrl._shutdown_done:
                ctrl._hookSearchReady.emit(hits)

        Thread(target=_run, name="crescent-hook-search", daemon=True).start()

    @Slot(object)
    def _on_hook_search_results(self, hits) -> None:
        if self._shutdown_done:
            return
        self._hook_search_results = list(hits or [])
        self.toastRequested.emit(tr('Found {arg0} hook candidate(s)', 'AppController').format(arg0=(len(self._hook_search_results))))
        self.stateChanged.emit()

    def _poll_hook(self) -> None:
        """Poll poll-based hook backends (ProcMemBackend) or legacy last_text hooks."""
        try:
            if self._hook is None:
                return
            backend = getattr(self._hook, "backend", None)
            poll_fn = getattr(backend, "poll", None) if backend is not None else None
            if callable(poll_fn) and self._running:
                # Process-memory scans block for milliseconds to seconds; run
                # them off the GUI thread with an in-flight guard so timer
                # ticks never pile up scans.
                if self._hook_poll_busy:
                    return
                self._hook_poll_busy = True
                self._hook_poll_gen += 1
                gen = self._hook_poll_gen

                def _done(_result) -> None:
                    if gen == self._hook_poll_gen:
                        self._hook_poll_busy = False

                self._run_background(
                    "hook_poll", poll_fn, on_ok=_done, on_error=_done,
                    guard=lambda: gen == self._hook_poll_gen,
                    name="crescent-hook-poll",
                )
                return
            if self._busy:
                return
            text = (getattr(self._hook, "last_text", "") or "").strip()
            if not text or text == self._hook_last_translated:
                return
            self._hook_last_translated = text
            self._translate_text(text, engine="hook")
        except Exception:
            pass

    _hook_last_translated: str = ""

    # -- TTS / Piper voice manager --------------------------------------
    @Slot()
    def refreshTtsVoices(self) -> None:
        if self._shutdown_done:
            return
        self._tts_voices_id += 1
        self.ttsVoicesRequested.emit(self._tts_voices_id, "")
        self._piper_list_id += 1
        self.piperListRequested.emit(self._piper_list_id)

    @Slot()
    def refreshPiperVoices(self) -> None:
        if self._shutdown_done:
            return
        self._piper_list_id += 1
        self.piperListRequested.emit(self._piper_list_id)

    @Slot(str, str, result=bool)
    def downloadPiperVoice(self, voice_id: str, source: str = "") -> bool:
        if self._shutdown_done:
            return False
        from ..tts import voices as voices_mod
        raw = str(voice_id or "").strip()
        src = str(source or "").strip()
        if "://" in raw and not src:
            src = raw
            try:
                raw = voices_mod.voice_id_from_url(raw)
            except Exception as exc:
                message = str(exc) or tr("Invalid Piper voice URL", 'AppController')
                self._piper_error = message
                self.piperChanged.emit()
                self.toastRequested.emit(message)
                return False
        try:
            vid = voices_mod.normalize_piper_voice_id(raw)
        except Exception as exc:
            message = str(exc) or tr("Invalid Piper voice id", 'AppController')
            self._piper_error = message
            self.piperChanged.emit()
            self.toastRequested.emit(message)
            return False
        if self._piper_busy:
            self.toastRequested.emit(
                tr("Another Piper voice operation is already running", 'AppController'))
            return False
        self._piper_download_id += 1
        self._piper_busy = True
        self._piper_operation = "download"
        self._piper_progress = 0.0
        self._piper_stage = tr("Queued", 'AppController')
        self._piper_error = ""
        self.piperChanged.emit()
        self.piperDownloadRequested.emit(
            self._piper_download_id, vid, src)
        return True

    @Slot(str, str, result=bool)
    def importPiperVoice(self, path: str, voice_id: str = "") -> bool:
        if self._shutdown_done:
            return False
        raw_path = str(path or "").strip()
        if not raw_path:
            message = tr("Choose a Piper .onnx model file to import", 'AppController')
            self._piper_error = message
            self.piperChanged.emit()
            self.toastRequested.emit(message)
            return False
        if self._piper_busy:
            self.toastRequested.emit(
                tr("Another Piper voice operation is already running", 'AppController'))
            return False
        self._piper_import_id += 1
        self._piper_busy = True
        self._piper_operation = "import"
        self._piper_progress = 0.0
        self._piper_stage = tr("Queued", 'AppController')
        self._piper_error = ""
        self.piperChanged.emit()
        self.piperImportRequested.emit(
            self._piper_import_id, raw_path, str(voice_id or "").strip())
        return True

    @Slot(str, result=bool)
    def removePiperVoice(self, voice_id: str) -> bool:
        if self._shutdown_done:
            return False
        raw = str(voice_id or "").strip()
        if not raw:
            message = tr("Piper voice id is required", 'AppController')
            self._piper_error = message
            self.piperChanged.emit()
            self.toastRequested.emit(message)
            return False
        if self._piper_busy:
            self.toastRequested.emit(
                tr("Another Piper voice operation is already running", 'AppController'))
            return False
        self._piper_remove_id += 1
        self._piper_busy = True
        self._piper_operation = "remove"
        self._piper_progress = 0.0
        self._piper_stage = tr("Queued", 'AppController')
        self._piper_error = ""
        self.piperChanged.emit()
        self.piperRemoveRequested.emit(self._piper_remove_id, raw)
        return True

    @Slot()
    def cancelPiperOperation(self) -> None:
        if self._shutdown_done or not self._piper_busy:
            return
        self._piper_stage = tr("Cancelling…", 'AppController')
        self.piperChanged.emit()
        self.piperCancelRequested.emit()

    @Slot(str)
    def speakText(self, text: str) -> None:
        if self._shutdown_done:
            return
        t = (text or "").strip() or self._last_dst.strip()
        if not t:
            self.toastRequested.emit(tr("Nothing to speak yet", 'AppController'))
            return
        options = {
            "engine": str(getattr(self.cfg, "tts_engine", "auto") or "auto"),
            "voice": str(getattr(self.cfg, "tts_voice", "") or ""),
            "rate": int(getattr(self.cfg, "tts_rate", 175) or 175),
            "duck": bool(getattr(self.cfg, "tts_duck_audio", False)),
            "duck_volume": int(getattr(self.cfg, "tts_duck_volume", 30) or 30),
        }
        self._tts_speak_id += 1
        self._tts_speaking = True
        self._tts_error = ""
        self.ttsChanged.emit()
        self.ttsSpeakRequested.emit(self._tts_speak_id, t, options)

    @Slot()
    def speakCurrent(self) -> None:
        target = str(getattr(self.cfg, "tts_target", "translation") or "translation").lower()
        text = self._last_src if target == "source" else self._last_dst
        self.speakText(text or self._last_dst or self._last_src)

    @Slot()
    def stopSpeaking(self) -> None:
        if not self._shutdown_done:
            self._tts_speak_id += 1
            if self._tts_speaking:
                self._tts_speaking = False
                self.ttsChanged.emit()
        try:
            self.ttsStopRequested.emit()
        except Exception:
            pass
        try:
            from ..tts.speak import stop
            stop()
        except Exception as exc:
            if not self._shutdown_done:
                self._tts_error = tr('Could not stop speech: {arg0}', 'AppController').format(arg0=(exc))
                self.ttsChanged.emit()
                self.toastRequested.emit(self._tts_error)

    @Slot(str)
    def retranslateText(self, text: str) -> None:
        """Re-translate a specific line (from Live or History)."""
        clean = (text or "").strip() or (self._last_src or "").strip()
        if not clean:
            self.toastRequested.emit(tr("Nothing to re-translate yet", 'AppController'))
            return
        self._translate_text(clean, engine="retranslate")

    @Slot()
    def clearCompareResults(self) -> None:
        if self._all_results:
            self._all_results = []
            self.stateChanged.emit()

    @Slot()
    def clearDictResults(self) -> None:
        if (self._dict_results or self._dict_query
                or self._dict_lookup_busy or self._dict_lookup_error):
            self._dict_req_id += 1
            self._dict_results = []
            self._dict_query = ""
            self._dict_lookup_busy = False
            self._dict_lookup_error = ""
            self.stateChanged.emit()

    # -- dictionary / Anki ---------------------------------------------
    @Slot(str)
    def setDictSource(self, source: str) -> None:
        try:
            from ..dict.service import normalize_source
            value = normalize_source(source)
        except Exception:
            value = str(source or "auto").strip().lower() or "auto"
        try:
            self._settings.setValue("dict_source", value)
        except Exception:
            pass
        self.cfg.dict_source = value
        try:
            self.cfg.save()
        except Exception:
            pass
        try:
            self._settings.refresh()
        except Exception:
            pass
        self._configure_worker()
        self._refresh_capabilities()
        self.stateChanged.emit()

    @Slot(bool)
    def setDictTokenizerEnabled(self, enabled: bool) -> None:
        """Toggle Japanese tokenization/furigana and apply immediately."""
        if self._shutdown_done:
            return
        value = bool(enabled)
        try:
            self._settings.setValue("dict_tokenizer", value)
        except Exception:
            pass
        self.cfg.dict_tokenizer = value
        try:
            self.cfg.save()
        except Exception:
            pass
        try:
            self._settings.refresh()
        except Exception:
            pass
        self._configure_worker()
        self._refresh_capabilities()
        self.stateChanged.emit()

    @Slot()
    def openDictionaryPanel(self) -> None:
        if self._shutdown_done or self._dict_panel_visible:
            return
        self._dict_panel_visible = True
        self.stateChanged.emit()

    @Slot()
    def closeDictionaryPanel(self) -> None:
        if self._shutdown_done or not self._dict_panel_visible:
            return
        self._dict_panel_visible = False
        self.stateChanged.emit()

    @Slot()
    def toggleDictionaryPanel(self) -> None:
        if self._dict_panel_visible:
            self.closeDictionaryPanel()
        else:
            self.openDictionaryPanel()

    def _replace_dict_capabilities(self) -> None:
        entries = self._dict_capability_entries()
        names = {str(entry.get("name")) for entry in entries
                 if isinstance(entry, dict)}
        caps = [cap for cap in self._capabilities
                if not (isinstance(cap, dict)
                        and str(cap.get("name")) in names)]
        caps.extend(entries)
        self._capabilities = caps

    def _apply_dict_status(self, status) -> None:
        if isinstance(status, dict) and status:
            self._dict_status = dict(status)
        else:
            self._refresh_dict_status_sync()
        self._replace_dict_capabilities()
        try:
            self._diagnostics_report = self._build_report()
        except Exception:
            pass

    @Slot()
    def refreshDictStatus(self) -> None:
        if self._shutdown_done:
            return
        self._dict_status_id += 1
        self.dictStatusRequested.emit(self._dict_status_id)

    @Slot()
    def clearDictError(self) -> None:
        if self._dict_error or self._dict_lookup_error:
            self._dict_error = ""
            self._dict_lookup_error = ""
            self.stateChanged.emit()

    @Slot(int, object, str)
    def _on_dict_status(self, req_id: int, status, err: str) -> None:
        if self._shutdown_done or req_id != self._dict_status_id:
            return
        if err:
            self._dict_error = str(err)
        else:
            self._dict_error = ""
            self._apply_dict_status(status)
        self.stateChanged.emit()

    def _start_dict_download(self, force: bool) -> None:
        if self._shutdown_done:
            return
        if self._dict_busy:
            self.toastRequested.emit(tr("A dictionary operation is already running", 'AppController'))
            return
        self._dict_download_id += 1
        self._dict_busy = True
        self._dict_operation = "update" if force else "download"
        self._dict_error = ""
        self.dictDownloadRequested.emit(self._dict_download_id, bool(force))
        self.stateChanged.emit()

    @Slot()
    def downloadJmdict(self) -> None:
        self._start_dict_download(False)

    @Slot()
    def updateJmdict(self) -> None:
        self._start_dict_download(True)

    @Slot()
    def refreshJmdict(self) -> None:
        self._start_dict_download(True)

    @Slot()
    def importYomitanDialog(self) -> None:
        if self._shutdown_done:
            return
        try:
            from PySide6.QtWidgets import QFileDialog
            path, _selected = QFileDialog.getOpenFileName(
                None,
                "Import Yomitan dictionary",
                str(Path.home()),
                "Yomitan dictionary (*.zip);;All files (*)",
            )
        except Exception as exc:
            self.toastRequested.emit(tr('Import dialog failed: {arg0}', 'AppController').format(arg0=(exc)))
            return
        if path:
            self.importYomitan(path)

    @Slot(str)
    def importYomitan(self, path: str) -> None:
        if self._shutdown_done:
            return
        clean = str(path or "").strip()
        if not clean:
            self.toastRequested.emit(tr("No Yomitan ZIP selected", 'AppController'))
            return
        if self._dict_busy:
            self.toastRequested.emit(tr("A dictionary operation is already running", 'AppController'))
            return
        self._dict_import_id += 1
        self._dict_busy = True
        self._dict_operation = "import"
        self._dict_error = ""
        self.dictImportRequested.emit(self._dict_import_id, clean)
        self.stateChanged.emit()

    @Slot(str)
    def removeYomitan(self, identifier: str) -> None:
        if self._shutdown_done:
            return
        clean = str(identifier or "").strip()
        if not clean:
            self.toastRequested.emit(tr("No dictionary selected", 'AppController'))
            return
        if self._dict_busy:
            self.toastRequested.emit(tr("A dictionary operation is already running", 'AppController'))
            return
        self._dict_remove_id += 1
        self._dict_busy = True
        self._dict_operation = "remove"
        self._dict_error = ""
        self.dictRemoveRequested.emit(self._dict_remove_id, clean)
        self.stateChanged.emit()

    def _finish_dict_operation(self, req_id: int, expected_id: int,
                               ok: bool, message: str, status) -> None:
        if self._shutdown_done or req_id != expected_id:
            return
        self._dict_busy = False
        self._dict_operation = ""
        self._dict_error = "" if ok else str(
            message or tr("Dictionary operation failed", 'AppController'))
        self._apply_dict_status(status)
        self.toastRequested.emit(str(
            message or (tr("Dictionary ready", 'AppController') if ok else tr("Dictionary operation failed", 'AppController'))))
        self.stateChanged.emit()

    @Slot(int, bool, str, object)
    def _on_dict_download_ready(self, req_id: int, ok: bool,
                                message: str, status) -> None:
        self._finish_dict_operation(
            req_id, self._dict_download_id, ok, message, status)

    @Slot(int, bool, str, object)
    def _on_dict_import_ready(self, req_id: int, ok: bool,
                              message: str, status) -> None:
        self._finish_dict_operation(
            req_id, self._dict_import_id, ok, message, status)

    @Slot(int, bool, str, object)
    def _on_dict_remove_ready(self, req_id: int, ok: bool,
                              message: str, status) -> None:
        self._finish_dict_operation(
            req_id, self._dict_remove_id, ok, message, status)

    @Slot(str)
    def lookupWord(self, word: str) -> None:
        if self._shutdown_done:
            return
        w = (word or "").strip() or (self._last_src.strip().split(" ")[0] if self._last_src else "")
        if not w:
            self.toastRequested.emit(tr("Nothing to look up", 'AppController'))
            return
        if self._dict_lookup_busy and w == self._dict_query:
            self.toastRequested.emit(tr("Dictionary lookup already in progress", 'AppController'))
            return
        self._dict_query = w
        self._dict_lookup_busy = True
        self._dict_lookup_error = ""
        self._dict_panel_visible = True
        self._dict_req_id += 1
        self.dictLookupRequested.emit(self._dict_req_id, w)
        self.stateChanged.emit()

    @Slot(int, str, object, str)
    def _on_dict_result(self, req_id: int, word: str, rows, err: str) -> None:
        if self._shutdown_done or req_id != self._dict_req_id:
            return
        self._dict_lookup_busy = False
        if err:
            self._dict_results = []
            message = tr('Dictionary failed: {arg0}', 'AppController').format(arg0=(err))
            self._dict_lookup_error = message
            self.toastRequested.emit(message)
        else:
            self._dict_results = list(rows or [])
            if not self._dict_results:
                message = tr("No dictionary entry for '{arg0}'", 'AppController').format(arg0=(word[:20]))
                self._dict_lookup_error = message
                self.toastRequested.emit(message)
            else:
                self._dict_lookup_error = ""
        self.stateChanged.emit()

    def _anki_setting(self, key: str, default=None):
        # An unsaved settings draft wins (Test/send validate what is on
        # screen); otherwise read the live cfg so direct runtime changes work.
        try:
            if (self._settings is not None
                    and getattr(self._settings, "dirty", False)):
                vals = self._settings.values
                if isinstance(vals, dict) and key in vals:
                    return vals.get(key)
        except Exception:
            pass
        return getattr(self.cfg, key, default)

    def _anki_common_payload(self) -> dict:
        from ..config import (
            _canon_anki_context_content,
            _canon_anki_duplicate_policy,
            _normalize_anki_tags,
        )
        host = (str(self._anki_setting(
            "anki_host", "http://127.0.0.1:8765") or "").strip()
            or "http://127.0.0.1:8765")
        deck = (str(self._anki_setting("anki_deck", "Default") or "").strip()
                or "Default")
        model = (str(self._anki_setting("anki_model", "Basic") or "").strip()
                 or "Basic")
        front_field = (str(self._anki_setting(
            "anki_front_field", "Front") or "").strip() or "Front")
        back_field = (str(self._anki_setting(
            "anki_back_field", "Back") or "").strip() or "Back")
        context_enabled = bool(self._anki_setting(
            "anki_context_enabled", False))
        context_field = (str(self._anki_setting(
            "anki_context_field", "Context") or "").strip() or "Context")
        context_content = _canon_anki_context_content(
            self._anki_setting("anki_context_content", "both"))
        duplicate_policy = _canon_anki_duplicate_policy(
            self._anki_setting("anki_duplicate_policy", "prevent"))
        tags = _normalize_anki_tags(
            self._anki_setting("anki_tags", ["crescent"]))
        return {
            "host": host,
            "deck": deck,
            "model": model,
            "front_field": front_field,
            "back_field": back_field,
            "tags": tags,
            "context_enabled": context_enabled,
            "context_field": context_field,
            "context_content": context_content,
            "duplicate_policy": duplicate_policy,
        }

    def _anki_context_lines(self, front: str) -> list[str]:
        lines = [str(item or "").strip() for item in list(self._context or [])]
        lines = [line for line in lines if line]
        clean_front = (front or "").strip()
        if lines and clean_front and lines[-1] == clean_front:
            lines = lines[:-1]
        try:
            limit = max(0, int(getattr(self.cfg, "context_lines", 5) or 0))
        except (TypeError, ValueError):
            limit = 5
        if limit <= 0:
            return []
        return lines[-limit:]

    def _anki_context_text(self, front: str, content: str) -> str:
        sentence = (front or "").strip()
        if content == "sentence":
            return sentence
        context = "\n".join(self._anki_context_lines(sentence))
        if content == "context":
            return context
        parts = []
        if context:
            parts.append(context)
        if sentence:
            parts.append(sentence)
        return "\n".join(parts)

    @Slot()
    def sendToAnki(self) -> None:
        self.sendLineToAnki(self._last_src, self._last_dst)

    @Slot(str, str)
    def sendLineToAnki(self, front: str, back: str) -> None:
        if self._shutdown_done:
            return
        front = (front or "").strip()
        back = (back or "").strip()
        if not front or not back:
            self._anki_send_busy = False
            self._anki_send_ok = False
            self._anki_send_status = tr("Nothing to send yet", 'AppController')
            self.toastRequested.emit(tr("Nothing to send yet", 'AppController'))
            self.stateChanged.emit()
            return
        common = self._anki_common_payload()
        extra_fields: dict[str, str] = {}
        if common["context_enabled"]:
            text = self._anki_context_text(
                front, str(common["context_content"]))
            if text:
                extra_fields[str(common["context_field"])] = text
        self._anki_req_id += 1
        self._anki_send_busy = True
        self._anki_send_ok = False
        self._anki_send_status = tr("Sending to Anki…", 'AppController')
        self.stateChanged.emit()
        self.ankiSendRequested.emit(self._anki_req_id, {
            "deck": common["deck"],
            "host": common["host"],
            "front": front,
            "back": back,
            "model": common["model"],
            "front_field": common["front_field"],
            "back_field": common["back_field"],
            "tags": list(common["tags"]),
            "extra_fields": extra_fields,
            "allow_duplicate": common["duplicate_policy"] == "allow",
            "duplicate_scope": "deck",
        })

    @Slot(int, bool, str)
    def _on_anki_result(self, req_id: int, ok: bool, message: str) -> None:
        if self._shutdown_done or req_id != self._anki_req_id:
            return
        self._anki_send_busy = False
        self._anki_send_ok = bool(ok)
        self._anki_send_status = str(message or (
            tr("Sent to Anki", 'AppController') if ok else tr("Anki request failed", 'AppController')))
        self.toastRequested.emit(self._anki_send_status)
        self.stateChanged.emit()

    def _anki_test_payload(self) -> dict:
        common = self._anki_common_payload()
        extra_fields = ([common["context_field"]]
                        if common["context_enabled"] else [])
        return {
            "host": common["host"],
            "deck": common["deck"],
            "model": common["model"],
            "front_field": common["front_field"],
            "back_field": common["back_field"],
            "extra_fields": extra_fields,
        }

    @Slot()
    def testAnkiConnection(self) -> None:
        if self._shutdown_done:
            return
        self._anki_test_req_id += 1
        self._anki_test_busy = True
        self._anki_test_ok = False
        self._anki_test_status = tr("Testing AnkiConnect and note type…", 'AppController')
        self.stateChanged.emit()
        self.ankiTestRequested.emit(
            self._anki_test_req_id, self._anki_test_payload())

    @Slot()
    def testAnki(self) -> None:
        self.testAnkiConnection()

    @Slot(int, bool, str)
    def _on_anki_test_result(self, req_id: int, ok: bool, message: str) -> None:
        if self._shutdown_done or req_id != self._anki_test_req_id:
            return
        self._anki_test_busy = False
        self._anki_test_ok = bool(ok)
        self._anki_test_status = str(message or (
            tr("Anki connection OK", 'AppController') if ok else tr("Anki connection test failed", 'AppController')))
        self.toastRequested.emit(self._anki_test_status)
        self.stateChanged.emit()

    # -- network API -----------------------------------------------------
    @Slot(bool)
    def setNetworkEnabled(self, enabled: bool) -> None:
        self._settings.setValue("network_enabled", bool(enabled))
        self.stateChanged.emit()

    def _apply_network(self) -> None:
        want = bool(getattr(self.cfg, "network_enabled", False))
        port = int(getattr(self.cfg, "network_port", 45727) or 45727)
        if self._api is not None and (
                not want or not self._api.running or self._api.port != port):
            self._api.stop()
            self._api = None
        if want and self._api is None:
            try:
                from ..network.server import ApiServer

                def _factory():
                    from ..pipeline import build_chain_from_config
                    return build_chain_from_config(
                        self.cfg, self.profile, use_cache=True)
                self._api = ApiServer(port=port, chain_factory=_factory)
                if self._api.start():
                    self.toastRequested.emit(tr('API listening on 127.0.0.1:{arg0}', 'AppController').format(arg0=(self._api.port)))
                else:
                    self.toastRequested.emit(tr("API failed to start", 'AppController'))
                    self._api = None
            except Exception as e:
                self.toastRequested.emit(tr('API failed: {arg0}', 'AppController').format(arg0=(e)))
                self._api = None

    # -- global trigger shortcut (portal GlobalShortcuts) ------------------
    @Slot(str, str)
    def _finish_global_hotkey_ui(self, status: str, toast: str) -> None:
        if self._shutdown_done:
            return
        self._global_hotkey_status = status
        if toast:
            self.toastRequested.emit(toast)
        self.stateChanged.emit()

    def _close_x11_hotkeys(self) -> None:
        with self._global_portal_lock:
            backend, self._x11_hotkeys = self._x11_hotkeys, None
            self._x11_trigger_key = None
        if backend is not None:
            try:
                backend.close()
            except Exception:
                pass

    def _apply_global_hotkeys(self) -> None:
        """Bind system-wide shortcuts when global_hotkey is on.

        X11 uses server-side XGrabKey grabs for capture/pause/overlay/region
        (active while the game has focus). Wayland uses the GlobalShortcuts
        portal for the capture trigger; portal binding blocks on a permission
        dialog, so it runs on a background thread and reports via toast.
        """
        want = bool(getattr(self.cfg, "global_hotkey", False))
        seq = str(getattr(self.cfg, "hotkey_capture", "") or "").strip()
        try:
            from ..hotkeys import (
                GlobalShortcutsPortal,
                Shortcut,
                X11GlobalHotkeys,
                portal_available,
            )
        except Exception as e:
            self._close_x11_hotkeys()
            self._global_hotkey_status = tr('Global shortcuts unavailable: {arg0}', 'AppController').format(arg0=(e))
            self.toastRequested.emit(self._global_hotkey_status)
            return

        x11_ok = (
            not self._wayland
            and not getattr(self, "headless", False)
            and X11GlobalHotkeys.available()
        )
        if x11_ok:
            items = [
                ("capture", "Crescent capture / trigger",
                 str(getattr(self.cfg, "hotkey_capture", "") or "").strip()),
                ("pause", "Crescent pause / resume",
                 str(getattr(self.cfg, "hotkey_pause", "") or "").strip()),
                ("overlay", "Crescent show / hide overlay",
                 str(getattr(self.cfg, "hotkey_overlay", "") or "").strip()),
                ("region", "Crescent pick region",
                 str(getattr(self.cfg, "hotkey_region", "") or "").strip()),
            ]
            shortcuts = [Shortcut(sid, desc, s) for sid, desc, s in items if s]
            if not want or not shortcuts:
                self._close_x11_hotkeys()
                self._global_hotkey_status = (
                    tr("No trigger key set — enter a shortcut to bind", 'AppController')
                    if (want and not shortcuts) else ""
                )
                self.stateChanged.emit()
                return
            bind_key = tuple((s.id, s.preferred_trigger) for s in shortcuts)
            with self._global_portal_lock:
                if self._x11_hotkeys is not None and self._x11_trigger_key == bind_key:
                    return
            self._close_x11_hotkeys()
            try:
                backend = X11GlobalHotkeys()
                backend.bind_many(shortcuts, self._on_global_shortcut)
            except Exception as e:
                self._global_hotkey_status = tr('X11 hotkeys failed: {arg0}', 'AppController').format(arg0=(e))
                self.toastRequested.emit(self._global_hotkey_status)
                self.stateChanged.emit()
                return
            with self._global_portal_lock:
                self._x11_hotkeys = backend
                self._x11_trigger_key = bind_key
            combos = ", ".join(s.preferred_trigger for s in shortcuts)
            self._global_hotkey_status = tr('Bound ({arg0})', 'AppController').format(arg0=(combos))
            self.toastRequested.emit(tr('X11 global hotkeys bound ({arg0})', 'AppController').format(arg0=(combos)))
            self.stateChanged.emit()
            return

        self._close_x11_hotkeys()
        if not want or not seq:
            with self._global_portal_lock:
                self._global_bind_seq += 1
                portal, self._global_portal = self._global_portal, None
                self._global_trigger_seq = ""
            if portal is not None:
                Thread(target=_safe_portal_close, args=(portal,),
                       name="crescent-globalhotkey-close", daemon=True).start()
            self._global_hotkey_status = (
                tr("No trigger key set — enter a shortcut to bind", 'AppController') if (want and not seq) else ""
            )
            return
        with self._global_portal_lock:
            if self._global_portal is not None and self._global_trigger_seq == seq:
                return
            portal, self._global_portal = self._global_portal, None
            self._global_trigger_seq = ""
        if portal is not None:
            Thread(target=_safe_portal_close, args=(portal,),
                   name="crescent-globalhotkey-close", daemon=True).start()
        if not portal_available():
            self._global_hotkey_status = tr("Global shortcuts unavailable (needs PyGObject)", 'AppController')
            self.toastRequested.emit(
                tr("Global shortcuts need PyGObject — the in-app trigger still works", 'AppController'))
            return
        self._global_bind_seq += 1
        bind_seq = self._global_bind_seq
        self._global_binding = True
        self._global_hotkey_status = tr('Waiting for portal confirmation ({arg0})…', 'AppController').format(arg0=(seq))
        ctrl = self

        def _post_ui(status: str, toast: str) -> None:
            try:
                from PySide6.QtCore import Q_ARG, QMetaObject, Qt
                QMetaObject.invokeMethod(
                    ctrl, "_finish_global_hotkey_ui",
                    Qt.ConnectionType.QueuedConnection,
                    Q_ARG(str, status), Q_ARG(str, toast),
                )
            except Exception:
                pass

        def bind():
            portal = None
            try:
                portal = GlobalShortcutsPortal()
                portal.bind_many(
                    [Shortcut("capture", "Crescent capture / trigger", seq)],
                    ctrl._on_global_shortcut)
                with ctrl._global_portal_lock:
                    stale = (
                        ctrl._shutdown_done
                        or bind_seq != ctrl._global_bind_seq
                        or not bool(getattr(ctrl.cfg, "global_hotkey", False))
                    )
                    if not stale:
                        ctrl._global_portal = portal
                        ctrl._global_trigger_seq = seq
                if stale:
                    _safe_portal_close(portal)
                    return
                _post_ui(
                    f"Bound ({seq})",
                    f"Global trigger bound ({seq}) — works while the game is focused",
                )
            except Exception as e:
                if portal is not None:
                    _safe_portal_close(portal)
                if not ctrl._shutdown_done and bind_seq == ctrl._global_bind_seq:
                    _post_ui(f"Bind failed: {e}", f"Global trigger failed: {e}")
            finally:
                if bind_seq == ctrl._global_bind_seq:
                    ctrl._global_binding = False

        Thread(target=bind, name="crescent-globalhotkey", daemon=True).start()

    @Slot(str)
    def _on_global_shortcut(self, shortcut_id: str) -> None:
        """Global shortcut callbacks arrive off the GUI thread (portal GLib
        pump or X11 event thread): marshal the action onto the GUI thread."""
        try:
            slots = {
                "capture": "triggerCapture",
                "pause": "togglePause",
                "overlay": "toggleOverlay",
                "region": "pickRegion",
            }
            slot = slots.get(str(shortcut_id))
            if not slot:
                return
            from PySide6.QtCore import QMetaObject, Qt
            QMetaObject.invokeMethod(self, slot, Qt.ConnectionType.QueuedConnection)
        except Exception:
            pass


    @Slot()
    def openConfigFolder(self) -> None:
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(config_dir())))
        except Exception:
            pass

    @Slot()
    def minimizeWindow(self) -> None:
        """Ask the QML shell to minimize (hide to tray when available)."""
        self.minimizeRequested.emit()

    @Slot()
    def toggleWindow(self) -> None:
        """Show or hide the main window (tray icon click)."""
        self.toggleWindowRequested.emit()

    @Slot()
    def requestActivate(self) -> None:
        """Raise and focus the running main window (second launch / IPC)."""
        self.activateRequested.emit()

    @Slot()
    def quitApp(self) -> None:
        """Quit through the app bootstrap so teardown stays in one place."""
        self.quitRequested.emit()

    @Slot()
    def runSelfTest(self) -> None:
        if self._self_test_running:
            return
        self._self_test.clear()
        self._self_test_running = True
        self.stateChanged.emit()
        portal_frame = self._live_portal_frame() if self.portalPinned else None
        self.selfTestRequested.emit(portal_frame)
        self.toastRequested.emit(tr("Running self-test…", 'AppController'))

    @Slot()
    def refreshDiagnostics(self) -> None:
        # Publish the cheap report immediately from cached state, then probe
        # the slow diagnostics/capability checks off the GUI thread.
        try:
            self._diagnostics_report = self._build_report()
        except Exception:
            pass
        self._refresh_capabilities()
        self.stateChanged.emit()

    @Slot()
    def copyDiagnostics(self) -> None:
        try:
            self._diagnostics_report = self._build_report()
        except Exception:
            pass
        self._refresh_capabilities()
        self.stateChanged.emit()
        self.copyText(self._diagnostics_report)

    @Slot()
    def exportDiagnostics(self) -> None:
        """Export a redacted diagnostics ZIP to a user-chosen save path."""
        from datetime import datetime

        from PySide6.QtWidgets import QFileDialog

        default_name = f"crescent-diagnostics-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
        path, _ = QFileDialog.getSaveFileName(
            None,
            "Export Diagnostics Bundle",
            str(Path.home() / default_name),
            "ZIP Archive (*.zip)",
        )
        if not path:
            return
        try:
            self._diagnostics_report = self._build_report()
        except Exception:
            pass
        self._refresh_capabilities()
        report_text = self._diagnostics_report
        dest = Path(path)
        try:
            from ..logging_setup import export_diagnostics
        except Exception as exc:
            self.toastRequested.emit(
                tr('Diagnostics export failed: {arg0}', 'AppController').format(
                    arg0=(exc,)))
            return

        def _export() -> str:
            return export_diagnostics(
                zip_path=dest,
                diagnostics_text=report_text,
            ).name

        def _done(zip_name) -> None:
            self.toastRequested.emit(
                tr('Diagnostics exported → {arg0}', 'AppController').format(
                    arg0=(zip_name,)))

        def _error(message) -> None:
            self.toastRequested.emit(
                tr('Diagnostics export failed: {arg0}', 'AppController').format(
                    arg0=(message,)))

        self._run_background(
            "export_diagnostics", _export, on_ok=_done, on_error=_error,
            name="crescent-diagnostics-export")

    # -- onboarding wizard -------------------------------------------------
    def _save_onboarding_state(self) -> None:
        try:
            self._onboarding_step = max(
                0, min(self._ONBOARDING_STEPS - 1, int(self._onboarding_step)))
        except (TypeError, ValueError):
            self._onboarding_step = 0
        self.cfg.onboarding_step = self._onboarding_step
        self.cfg.onboarding_completed = bool(self._onboarding_completed)
        self.cfg.onboarding_skipped = bool(self._onboarding_skipped)
        self.cfg.onboarding_done = bool(
            self._onboarding_completed or self._onboarding_skipped)
        self.cfg.onboarding_wizard_version = 1
        try:
            self.cfg.save()
        except Exception:
            pass
        try:
            self._settings.refresh()
        except Exception:
            pass

    def _onboarding_duplicate_hotkeys(self, values: dict) -> list[str]:
        seen: dict[str, str] = {}
        dups: list[str] = []
        for key in self._ONBOARDING_HOTKEY_KEYS:
            try:
                seq = str((values or {}).get(key, "") or "").strip().upper()
            except Exception:
                seq = ""
            if not seq:
                continue
            if seq in seen:
                if seq not in dups:
                    dups.append(seq)
            else:
                seen[seq] = key
        return dups

    def _onboarding_draft_updates(self, keys) -> dict:
        values = getattr(self._settings, "values", {}) or {}
        baseline = getattr(self._settings, "_baseline", {}) or {}
        updates: dict = {}
        for key in keys:
            if key not in values:
                continue
            try:
                current = getattr(self.cfg, key, None)
                val = values.get(key)
            except Exception:
                continue
            if val != baseline.get(key, current) and val != current:
                updates[key] = val
        return updates

    def _sync_onboarding_languages_from_settings(self) -> None:
        updates = self._onboarding_draft_updates(("src_lang", "dst_lang"))
        if not updates:
            return
        try:
            self._settings.commitValues(updates)
        except Exception:
            pass
        for key, raw in updates.items():
            val = str(raw or "")
            if getattr(self.profile, key, "") != val:
                setattr(self.profile, key, val)
                try:
                    self.profile.save()
                except Exception:
                    pass
                try:
                    self._profile_editor.commitField(key, val)
                except Exception:
                    pass

    def _commit_onboarding_settings(self) -> None:
        updates = self._onboarding_draft_updates(self._ONBOARDING_SETTING_KEYS)
        if updates:
            try:
                self._settings.commitValues(updates)
            except Exception:
                pass
            for key in ("src_lang", "dst_lang"):
                if key in updates:
                    val = str(updates[key] or "")
                    if getattr(self.profile, key, "") != val:
                        setattr(self.profile, key, val)
                        try:
                            self.profile.save()
                        except Exception:
                            pass
                        try:
                            self._profile_editor.commitField(key, val)
                        except Exception:
                            pass
        self._onboarding_hotkey_error = ""
        try:
            dups = self._onboarding_duplicate_hotkeys(self._settings.values)
        except Exception:
            dups = []
        if dups:
            self._onboarding_hotkey_error = tr("Duplicate binding: ", 'AppController') + ", ".join(dups)
        try:
            self.cfg.save()
        except Exception:
            pass
        try:
            self._profile_editor.refreshGlobals()
        except Exception:
            pass
        try:
            self.shortcutsChanged.emit()
        except Exception:
            pass
        try:
            self._configure_worker()
        except Exception:
            pass
        try:
            self._apply_overlay()
            self._sync_poll_interval()
        except Exception:
            pass
        try:
            self._apply_global_hotkeys()
        except Exception:
            pass

    @Slot(int)
    def setOnboardingStep(self, step: int) -> None:
        if not self.onboardingVisible:
            return
        try:
            target = int(step)
        except (TypeError, ValueError):
            return
        target = max(0, min(self._ONBOARDING_STEPS - 1, target))
        if target == self._onboarding_step:
            return
        self._onboarding_step = target
        self._save_onboarding_state()
        self.stateChanged.emit()

    @Slot()
    def onboardingNext(self) -> None:
        if not self.onboardingVisible:
            return
        self.setOnboardingStep(self._onboarding_step + 1)

    @Slot()
    def onboardingBack(self) -> None:
        if not self.onboardingVisible:
            return
        self.setOnboardingStep(self._onboarding_step - 1)

    @Slot()
    def skipOnboarding(self) -> None:
        self._cancel_onboarding_test(clear=True)
        self._onboarding_completed = False
        self._onboarding_skipped = True
        self._onboarding_done = True
        self._onboarding_hotkey_error = ""
        self._save_onboarding_state()
        self.toastRequested.emit(tr("Setup skipped — reopen it from Settings → Advanced", 'AppController'))
        self.stateChanged.emit()

    @Slot()
    def onboardingSkip(self) -> None:
        self.skipOnboarding()

    @Slot()
    def finishOnboarding(self) -> None:
        if self._shutdown_done:
            return
        self._cancel_onboarding_test(clear=True)
        self._commit_onboarding_settings()
        self._onboarding_completed = True
        self._onboarding_skipped = False
        self._onboarding_done = True
        self._onboarding_step = 0
        self._save_onboarding_state()
        if self._current_page != 0:
            self.setCurrentPage(0)
        if self._onboarding_hotkey_error:
            self.toastRequested.emit(self._onboarding_hotkey_error)
        else:
            self.toastRequested.emit(tr("Setup complete — ready to translate", 'AppController'))
        self.stateChanged.emit()

    @Slot()
    def onboardingFinish(self) -> None:
        self.finishOnboarding()

    @Slot()
    def resetOnboarding(self) -> None:
        self._cancel_onboarding_test(clear=True)
        self._onboarding_completed = False
        self._onboarding_skipped = False
        self._onboarding_done = False
        self._onboarding_step = 0
        self._onboarding_hotkey_error = ""
        self._save_onboarding_state()
        self.toastRequested.emit(tr("Setup wizard opened", 'AppController'))
        self.stateChanged.emit()

    @Slot()
    def reopenOnboarding(self) -> None:
        self.resetOnboarding()

    @Slot(str, str)
    def setOnboardingLanguage(self, field: str, value: str) -> None:
        if field not in ("src_lang", "dst_lang"):
            return
        from ..languages import LANGUAGE_SET, LANGUAGES
        v = str(value or "").strip()
        if v in ("Not set", "Not Set"):
            v = ""
        if field == "src_lang" and v.lower() == "auto":
            v = "auto"
        elif v and v not in LANGUAGE_SET:
            canonical = next(
                (lang for lang in LANGUAGES if lang.lower() == v.lower()), None)
            if canonical is None:
                self.toastRequested.emit(tr('Unsupported language: {arg0}', 'AppController').format(arg0=(value)))
                return
            v = canonical
        setattr(self.profile, field, v)
        self.profile.last_used = time.time()
        try:
            self.profile.save()
        except Exception:
            pass
        try:
            self._profile_editor.commitField(field, v)
        except Exception:
            pass
        try:
            self._settings.commitValues({field: v})
        except Exception:
            pass
        try:
            self.cfg.save()
        except Exception:
            pass
        try:
            self._configure_worker()
            self._apply_overlay()
            self._sync_poll_interval()
        except Exception:
            pass
        self.stateChanged.emit()

    def _cancel_onboarding_test(self, *, clear: bool = False) -> None:
        cancel = getattr(self, "_onboarding_test_cancel", None)
        if cancel is not None:
            try:
                cancel.set()
            except Exception:
                pass
            self._onboarding_test_cancel = None
        if getattr(self, "_onboarding_test_running", False):
            self._onboarding_test_id -= 1
            self._onboarding_test_running = False
        if clear:
            self._onboarding_test_src = ""
            self._onboarding_test_dst = ""
            self._onboarding_test_provider = ""
            self._onboarding_test_error = ""

    @Slot(str)
    def testOnboardingTranslation(self, text: str = "") -> None:
        if self._shutdown_done:
            return
        sample = str(text or "").strip()
        if not sample:
            self._cancel_onboarding_test(clear=True)
            self._onboarding_test_error = tr("Enter some text to translate", 'AppController')
            self.stateChanged.emit()
            return
        if self._onboarding_test_running:
            self.toastRequested.emit(tr("Test translation already running", 'AppController'))
            return
        self._sync_onboarding_languages_from_settings()
        self._onboarding_test_id -= 1
        req_id = self._onboarding_test_id
        cancel = InputCancellation()
        self._onboarding_test_cancel = cancel
        self._onboarding_test_running = True
        self._onboarding_test_src = sample
        self._onboarding_test_dst = ""
        self._onboarding_test_provider = ""
        self._onboarding_test_error = ""
        job = {
            "text": sample,
            "engine": "text",
            "onboarding_test": True,
            "cfg": asdict(self.cfg),
            "profile": asdict(self.profile),
            "context": [],
            "cancel": cancel,
            "translation_memory_path": str(self.translation_memory.path),
        }
        self.stateChanged.emit()
        self.onboardingTestRequested.emit(req_id, job)

    @Slot(str)
    def onboardingTestTranslation(self, text: str = "") -> None:
        self.testOnboardingTranslation(text)

    def _on_onboarding_test_result(self, request_id: int, result) -> None:
        if self._shutdown_done:
            return
        if request_id != self._onboarding_test_id or not self._onboarding_test_running:
            return
        self._onboarding_test_running = False
        self._onboarding_test_cancel = None
        if not isinstance(result, dict):
            result = {"error": tr("Invalid translation result", "AppController")}
        if result.get("error"):
            self._onboarding_test_error = str(result.get("error"))
            self._onboarding_test_dst = ""
            self._onboarding_test_provider = ""
        else:
            self._onboarding_test_error = ""
            src = str(result.get("src") or "")
            if src:
                self._onboarding_test_src = src
            self._onboarding_test_dst = str(result.get("dst") or "")
            self._onboarding_test_provider = str(result.get("provider") or "")
            if not self._onboarding_test_dst:
                self._onboarding_test_error = tr("No translation returned", 'AppController')
        self.stateChanged.emit()

    @Slot(result=str)
    def applyOnboardingHotkeys(self) -> str:
        self._commit_onboarding_settings()
        self.stateChanged.emit()
        return self._onboarding_hotkey_error or self._global_hotkey_status

    @Slot()
    def refreshOnboardingCapabilities(self) -> None:
        self._refresh_capabilities()
        self.stateChanged.emit()

    @Slot()
    def clearContext(self) -> None:
        n = len(self._context)
        self._reset_context()
        self.recent_history.resetSession()
        self.historyChanged.emit()
        self.resetStateRequested.emit()
        self.toastRequested.emit(
            tr('Context cleared ({arg0} line{arg1})', 'AppController').format(arg0=(n), arg1=('s' if n != 1 else '')) if n
            else tr("Context already empty", 'AppController'))

    @Slot()
    def clearError(self) -> None:
        self._error_text = ""
        self.stateChanged.emit()

    @Slot()
    def dismissOverlap(self) -> None:
        self._overlay_overlap = False
        self._overlap_muted = True
        self.stateChanged.emit()

    @Slot()
    def dismissAppOverlap(self) -> None:
        self._app_overlap = False
        self._app_overlap_muted = True
        self.stateChanged.emit()

    @Slot()
    def dismissRegionStale(self) -> None:
        self._region_stale_muted = True
        self.stateChanged.emit()

    @Slot(int)
    def setCurrentPage(self, page: int) -> None:
        page = max(0, min(4, int(page)))
        if page != self._current_page:
            self._current_page = page
            if page != 0 and self._overlay_quick_open:
                self._overlay_quick_open = False
            if page == 1:
                emit_capture = False
                with self._capture_lock:
                    if self._pending_capture is not None:
                        png, w, h = self._pending_capture
                        self._pending_capture = None
                        self._last_capture_png = png
                        self._capture_w = w
                        self._capture_h = h
                        self._capture_image = None
                        self._capture_image_rev = -1
                        self._capture_revision += 1
                        emit_capture = True
                if emit_capture:
                    self.captureImageChanged.emit()
            if page == 4:
                self._refresh_capabilities()
            self.stateChanged.emit()

    @Slot(int)
    def setSettingsPage(self, page: int) -> None:
        page = max(0, min(7, int(page)))
        if page != self._settings_page:
            self._settings_page = page
            self.stateChanged.emit()

    # ==================================================================
    # Overlay
    # ==================================================================
    def _ov(self, key: str, default=None):
        """Effective overlay value: per-profile override wins, else global."""
        try:
            pv = getattr(self.profile, key, None)
            if isinstance(pv, str):
                if pv.strip() not in ("", "__inherit__", "inherit"):
                    return pv
            elif pv is not None:
                return pv
        except Exception:
            pass
        try:
            return getattr(self.cfg, key, default)
        except Exception:
            return default

    def _ov_str(self, key: str, default: str = "") -> str:
        v = self._ov(key, default)
        return str(v if v is not None else default)

    def _ov_int(self, key: str, default: int) -> int:
        v = self._ov(key, default)
        if v is None:
            return int(default)
        try:
            return int(v)
        except (TypeError, ValueError):
            return int(default)

    def _ov_float(self, key: str, default: float) -> float:
        v = self._ov(key, default)
        if v is None:
            return float(default)
        try:
            return float(v)
        except (TypeError, ValueError):
            return float(default)

    def _create_overlay(self) -> None:
        if self.headless or self.overlay is not None:
            return
        try:
            from .overlay import make_overlay
            self.overlay = make_overlay(
                opacity=float(self._ov("overlay_plate_opacity", 0.72)),
                font_pt=int(self._ov("overlay_font_pt", 14) or 14))
            self._overlay_backend = (
                "layer-shell" if type(self.overlay).__name__ == "LayerOverlay" else "qt")
            self._wire_hide_on_blur()
        except Exception as e:
            self.overlay = None
            self._overlay_backend = "none"
            self._set_error(tr('Overlay unavailable: {arg0}', 'AppController').format(arg0=(e)))

    def _wire_hide_on_blur(self) -> None:
        try:
            from PySide6.QtGui import QGuiApplication
            app = QGuiApplication.instance()
            if app is None or getattr(self, "_blur_hooked", False):
                return
            try:
                app.focusWindowChanged.connect(self._on_focus_window)
                self._blur_hooked = True
            except Exception:
                pass
        except Exception:
            pass

    def _recover_overlay(self) -> bool:
        """Restart a crashed LayerOverlay once, or fall back to Qt OverlayWindow."""
        if self.headless:
            return False
        ov = self.overlay
        if ov is not None and type(ov).__name__ == "LayerOverlay":
            try:
                ov.close()
                if ov.start():
                    self._apply_overlay()
                    return True
            except Exception:
                pass
            try:
                from .overlay import OverlayWindow
                fallback = OverlayWindow(
                    opacity=float(self._ov("overlay_plate_opacity", 0.72)),
                    font_pt=int(self._ov("overlay_font_pt", 14) or 14),
                )
                fallback.start()
                self.overlay = fallback
                self._overlay_backend = "qt"
                self._overlay_visible = False
                self._apply_overlay()
                self.toastRequested.emit(
                    tr("Layer-shell overlay exited — switched to Qt fallback overlay", 'AppController'))
                self.stateChanged.emit()
                return True
            except Exception:
                self.overlay = None
                self._overlay_backend = "none"
                self._overlay_visible = False
                self.stateChanged.emit()
                return False
        return False

    @Slot(object)
    def _on_focus_window(self, _win=None) -> None:
        """Hide overlay while the user works in Crescent (game lost focus)."""
        try:
            if not bool(getattr(self.cfg, "overlay_hide_on_blur", False)):
                return
            if self.overlay is None or (not self._shown[1] and not self._overlay_visible):
                return
            from PySide6.QtGui import QGuiApplication
            app = QGuiApplication.instance()
            focused = app.focusWindow() if app is not None else None
            if focused is not None:
                self._hide_overlay(silent=True)
                self.stateChanged.emit()
            elif self._running and not self._overlay_visible and self._shown[1]:
                # Paused means off: never pop the overlay back on while the
                # user is in the game and translation is stopped.
                try:
                    self.overlay.show_text(*self._shown)
                    self._overlay_visible = True
                except Exception:
                    if self._recover_overlay():
                        try:
                            self.overlay.show_text(*self._shown)
                            self._overlay_visible = True
                        except Exception:
                            pass
                self.stateChanged.emit()
        except Exception:
            pass

    def _apply_overlay(self) -> None:
        ov = self.overlay
        if ov is None:
            return
        ox = self._ov_int("overlay_offset_x", 0)
        oy = self._ov_int("overlay_offset_y", -12)
        show_provider = self._ov("overlay_show_provider", False)
        show_provider = False if show_provider is None else bool(show_provider)
        plate_opacity = self._ov_float("overlay_plate_opacity", 0.72)
        text_opacity = self._ov_float("overlay_text_opacity", 1.0)
        src_opacity = self._ov_float("overlay_src_opacity", 0.85)
        font_pt = max(8, self._ov_int("overlay_font_pt", 14))
        max_lines = max(1, self._ov_int("overlay_max_lines", 4))
        max_width = max(10, self._ov_int("overlay_max_width_pct", 60))
        fade_ms = max(0, self._ov_int("overlay_fade_ms", 120))
        radius_v = self._ov_int("overlay_radius", 10)
        calls = (
            ("set_plate_opacity", (plate_opacity,)),
            ("set_text_opacity", (text_opacity,)),
            ("set_src_opacity", (src_opacity,)),
            ("set_opacity", (plate_opacity,)),
            ("set_font", (font_pt,)),
            ("set_mode", (self._ov_str("overlay_mode", "translation") or "translation",)),
            ("set_anchor", (self._ov_str("overlay_anchor", "above") or "above",)),
            ("set_offsets", (ox, oy)),
            ("set_max_lines", (max_lines,)),
            ("set_max_width", (max_width,)),
            ("set_region", tuple(self.profile.region.as_tuple())),
            ("set_click_through", (bool(getattr(self.cfg, "overlay_click_through", True)),)),
            ("set_show_edges", (bool(self._ov("overlay_show_edges", False)),)),
            ("set_show_provider", (show_provider,)),
            ("set_monitor", (str(getattr(self.cfg, "overlay_monitor", "auto") or "auto"),)),
            ("set_fade", (fade_ms,)),
            ("set_text_color", (self._ov_str("overlay_text_color", ""),)),
            ("set_plate_color", (self._ov_str("overlay_plate_color", ""),)),
            ("set_src_color", (self._ov_str("overlay_src_color", ""),)),
            ("set_edge_color", (self._ov_str("overlay_edge_color", ""),)),
            ("set_font_family", (self._ov_str("overlay_font_family", ""),)),
            ("set_font_weight", (self._ov_str("overlay_font_weight", "medium") or "medium",)),
            ("set_text_align", (self._ov_str("overlay_text_align", "left") or "left",)),
            ("set_radius", (radius_v,)),
        )
        pad_x = self._ov_int("overlay_pad_x", 14)
        pad_y = self._ov_int("overlay_pad_y", 10)
        with _overlay_batch(ov):
            for name, args in calls:
                fn = getattr(ov, name, None)
                if fn is None:
                    continue
                try:
                    fn(*args)
                except Exception:
                    pass
            try:
                set_pad = getattr(ov, "set_padding", None)
                if set_pad is not None:
                    set_pad(pad_x, pad_y)
            except Exception:
                pass
            try:
                set_lh = getattr(ov, "set_line_height", None)
                if set_lh is not None:
                    set_lh(self._ov_float("overlay_line_height", 1.25))
            except Exception:
                pass
            # Picked-area edges: main region + extra regions, independent of
            # the subtitle plate. Both backends expose set_capture_regions().
            try:
                set_edges = getattr(ov, "set_capture_regions", None)
                if set_edges is not None:
                    regs = []
                    try:
                        for r in self.profile.all_regions():
                            regs.append({"x": int(r.x), "y": int(r.y),
                                         "w": int(r.w), "h": int(r.h)})
                    except Exception:
                        regs = [dict(zip(("x", "y", "w", "h"),
                                         self.profile.region.as_tuple()))]
                    # A pinned window's region is window-local; the portal
                    # exposes no window position, so those rects cannot be
                    # mapped to the screen. Fail closed instead of drawing
                    # misleading edges near the monitor origin.
                    visible = (bool(self._ov("overlay_show_region_edges", False))
                               and bool(self._running)
                               and not bool(getattr(self.profile,
                                                     "region_window_local", False)))
                    color = self._ov_str("overlay_region_edge_color", "") or "#cba6f7"
                    width = max(1, self._ov_int("overlay_region_edge_width", 2))
                    set_edges(regs, visible, color, width)
            except Exception:
                pass

    def _overlay_blocks(self, src: str, dst: str, blocks: list[dict], provider: str) -> None:
        if self.overlay is None:
            return
        self._shown = (src, dst, provider)
        self._shown_blocks = list(blocks or [])
        if self._running and bool(getattr(self.cfg, "overlay_hide_on_blur", False)):
            try:
                app = QGuiApplication.instance()
                if app is not None and app.focusWindow() is not None:
                    return
            except Exception:
                pass
        for attempt in range(2):
            try:
                self._apply_overlay()
                show_fn = getattr(self.overlay, "show_blocks", None)
                if callable(show_fn):
                    show_fn(src, dst, blocks, provider)
                else:
                    self.overlay.show_text(src, dst, provider)
                self._overlay_visible = True
                return
            except Exception:
                self._overlay_visible = False
                if attempt == 0 and self._recover_overlay():
                    continue
                return

    def _overlay_text(self, src: str, dst: str, provider: str) -> None:
        if self.overlay is None:
            return
        self._shown = (src, dst, provider)
        if self._running and bool(getattr(self.cfg, "overlay_hide_on_blur", False)):
            try:
                app = QGuiApplication.instance()
                if app is not None and app.focusWindow() is not None:
                    return
            except Exception:
                pass
        for attempt in range(2):
            try:
                # Style/region geometry is batched inside _apply_overlay and only
                # sends when something actually changed; show_text carries the
                # line in a single update.
                self._apply_overlay()
                self.overlay.show_text(src, dst, provider)
                self._overlay_visible = True
                try:
                    secs = self._ov("overlay_auto_hide_s", 0.0)
                    secs_f = float(secs or 0.0)
                except (TypeError, ValueError):
                    secs_f = 0.0
                if secs_f > 0:
                    self._auto_hide_seq = getattr(self, "_auto_hide_seq", 0) + 1
                    seq = self._auto_hide_seq
                    shown = (src, dst, provider)
                    QTimer.singleShot(
                        int(secs_f * 1000),
                        lambda s=seq, sh=shown: self._maybe_auto_hide(s, sh),
                    )
                return
            except Exception:
                self._overlay_visible = False
                if attempt == 0 and self._recover_overlay():
                    continue
                return

    def _maybe_auto_hide(self, seq: int, shown: tuple) -> None:
        try:
            if getattr(self, "_auto_hide_seq", 0) != seq:
                return
            if tuple(self._shown) != tuple(shown):
                return
            if self._overlay_visible:
                self._hide_overlay()
                self.stateChanged.emit()
        except Exception:
            pass

    def _overlay_error(self, src: str, message: str) -> None:
        if self.overlay is None:
            return
        self._shown = (src, message, "err")
        for attempt in range(2):
            try:
                self.overlay.show_error(src, message)
                self._overlay_visible = True
                return
            except Exception:
                self._overlay_visible = False
                if attempt == 0 and self._recover_overlay():
                    continue
                return

    def _hide_overlay(self, silent: bool = False) -> None:
        if self.overlay is None:
            return
        try:
            # Bump the auto-hide sequence so a pending auto-hide timer
            # cannot re-hide (or mis-fire) after a manual hide/show.
            self._auto_hide_seq = getattr(self, "_auto_hide_seq", 0) + 1
            hide = getattr(self.overlay, "hide", None)
            if hide is not None:
                hide()
            self._overlay_visible = False
        except Exception:
            self._overlay_visible = False

    @Slot()
    def toggleOverlay(self) -> None:
        """Hide the overlay, or re-show the last line if hidden."""
        if self._overlay_visible:
            self._hide_overlay()
        elif self.overlay is not None and self._shown[1]:
            for attempt in range(2):
                try:
                    anchor = self._ov_str("overlay_anchor", "bottom").strip().lower()
                    show_blocks = getattr(self.overlay, "show_blocks", None)
                    if anchor == "inplace" and self._shown_blocks and callable(show_blocks):
                        show_blocks(self._shown[0], self._shown[1], self._shown_blocks, self._shown[2])
                    else:
                        self.overlay.show_text(*self._shown)
                    self._overlay_visible = True
                    break
                except Exception:
                    self._overlay_visible = False
                    if attempt == 0 and self._recover_overlay():
                        continue
                    break
        else:
            self.toastRequested.emit(tr("Overlay hidden — translate something first to show it", 'AppController'))
        self.stateChanged.emit()

    def _has_profile_position_override(self) -> bool:
        return (
            str(getattr(self.profile, "overlay_anchor", "") or "").strip()
            not in ("", "__inherit__", "inherit")
            or getattr(self.profile, "overlay_offset_x", None) is not None
            or getattr(self.profile, "overlay_offset_y", None) is not None
        )

    def _estimate_overlay_rect(self) -> tuple[int, int, int, int]:
        """Current overlay plate rect in screen pixels (same math as overlap)."""
        try:
            overrides = None
            if not self._has_profile_position_override() and self._settings is not None:
                vals = self._settings.values
                overrides = {
                    "overlay_anchor": vals.get("overlay_anchor", self.cfg.overlay_anchor),
                    "overlay_offset_x": vals.get("overlay_offset_x", self.cfg.overlay_offset_x),
                    "overlay_offset_y": vals.get("overlay_offset_y", self.cfg.overlay_offset_y),
                }
            return self._overlay_rect_estimate(overrides=overrides)
        except Exception:
            return (0, 0, 400, 120)

    @Slot()
    def pickOverlayPosition(self) -> None:
        """Drag the whole overlay plate; save and keep numeric offsets in sync."""
        try:
            rect = self._estimate_overlay_rect()
            from .selector import pick_overlay_position
            pos = pick_overlay_position(rect)
        except Exception as e:
            self.toastRequested.emit(tr('Overlay move failed: {arg0}', 'AppController').format(arg0=(e)))
            return
        if not pos:
            return
        try:
            nx, ny = int(pos[0]), int(pos[1])
        except (TypeError, ValueError):
            return
        rx, ry = int(self.profile.region.x), int(self.profile.region.y)
        ox, oy = nx - rx, ny - ry
        # Mouse placement is explicit: switch to manual so the plate stays
        # where dropped regardless of the previous anchor, and persist at once.
        if self._has_profile_position_override():
            updates = {
                "overlay_anchor": "manual",
                "overlay_offset_x": int(ox),
                "overlay_offset_y": int(oy),
            }
            try:
                self._profile_editor.commitValues(updates)
            except Exception:
                for key, value in updates.items():
                    setattr(self.profile, key, value)
            try:
                self.profile.save()
            except Exception:
                pass
        else:
            self._settings.commitValues({
                "overlay_anchor": "manual",
                "overlay_offset_x": int(ox),
                "overlay_offset_y": int(oy),
            })
            self.cfg.save()
            self._profile_editor.refreshGlobals()
        self._apply_overlay()
        self._unmute_overlap()
        self._update_overlay_overlap()
        self.toastRequested.emit(tr("Overlay position saved", 'AppController'))
        self.stateChanged.emit()

    @Slot()
    def openOverlayQuickControls(self) -> None:
        if self._shutdown_done or self._overlay_quick_open:
            return
        self._overlay_quick_open = True
        self.stateChanged.emit()

    @Slot()
    def closeOverlayQuickControls(self) -> None:
        if self._shutdown_done or not self._overlay_quick_open:
            return
        self._overlay_quick_open = False
        self.stateChanged.emit()

    @Slot()
    def toggleOverlayQuickControls(self) -> None:
        if self._overlay_quick_open:
            self.closeOverlayQuickControls()
        else:
            self.openOverlayQuickControls()

    def _has_profile_font_override(self) -> bool:
        value = getattr(self.profile, "overlay_font_pt", None)
        return value is not None and str(value).strip() not in (
            "", "__inherit__", "inherit")

    def _write_overlay_placement(self, *, font_pt=None,
                                 position: dict | None = None) -> None:
        if font_pt is not None:
            if self._has_profile_font_override():
                updates = {"overlay_font_pt": int(font_pt)}
                try:
                    self._profile_editor.commitValues(updates)
                except Exception:
                    self.profile.overlay_font_pt = int(font_pt)
                try:
                    self.profile.save()
                except Exception:
                    pass
            else:
                updates = {"overlay_font_pt": int(font_pt)}
                try:
                    self._settings.commitValues(updates)
                except Exception:
                    self.cfg.overlay_font_pt = int(font_pt)
                try:
                    self.cfg.save()
                except Exception:
                    pass
                try:
                    self._profile_editor.refreshGlobals()
                except Exception:
                    pass
        if position:
            if self._has_profile_position_override():
                updates = dict(position)
                try:
                    self._profile_editor.commitValues(updates)
                except Exception:
                    for key, value in updates.items():
                        setattr(self.profile, key, value)
                try:
                    self.profile.save()
                except Exception:
                    pass
            else:
                try:
                    self._settings.commitValues(position)
                except Exception:
                    for key, value in position.items():
                        setattr(self.cfg, key, value)
                try:
                    self.cfg.save()
                except Exception:
                    pass
                try:
                    self._profile_editor.refreshGlobals()
                except Exception:
                    pass
        self._apply_overlay()
        self._unmute_overlap()
        self._update_overlay_overlap()
        self.stateChanged.emit()

    @Slot(int, result=int)
    def setOverlayFontPt(self, pt: int) -> int:
        if self._shutdown_done:
            return self.overlayFontPt
        try:
            value = max(8, min(64, int(pt)))
        except (TypeError, ValueError):
            return self.overlayFontPt
        self._write_overlay_placement(font_pt=value)
        self.toastRequested.emit(tr('Overlay font size: {arg0} pt', 'AppController').format(arg0=(value)))
        return value

    @Slot(int, result=int)
    def adjustOverlayFont(self, delta: int) -> int:
        try:
            step = int(delta)
        except (TypeError, ValueError):
            step = 0
        return self.setOverlayFontPt(self.overlayFontPt + step)

    @Slot(str, result=bool)
    def setOverlayAnchor(self, anchor: str) -> bool:
        if self._shutdown_done:
            return False
        value = str(anchor or "").strip().lower()
        if value not in ("above", "below", "top", "bottom", "manual",
                         "inplace"):
            self.toastRequested.emit(tr("Unknown overlay position", 'AppController'))
            return False
        self._write_overlay_placement(
            position={"overlay_anchor": value})
        self.toastRequested.emit(tr('Overlay position: {arg0}', 'AppController').format(arg0=(value)))
        return True

    @Slot(str, result=bool)
    def setOverlayPositionPreset(self, anchor: str) -> bool:
        return self.setOverlayAnchor(anchor)

    @Slot(int, int, result=bool)
    def nudgeOverlay(self, dx: int, dy: int) -> bool:
        if self._shutdown_done:
            return False
        try:
            step_x, step_y = int(dx), int(dy)
        except (TypeError, ValueError):
            return False
        if step_x == 0 and step_y == 0:
            return True
        anchor = self.overlayAnchor
        if anchor != "manual":
            try:
                rx, ry = int(self.profile.region.x), int(self.profile.region.y)
                est_x, est_y, _w, _h = self._overlay_rect_estimate()
                base_x, base_y = est_x - rx, est_y - ry
            except Exception:
                base_x = self._ov_int("overlay_offset_x", 0)
                base_y = self._ov_int("overlay_offset_y", -12)
            nx = max(-2000, min(2000, base_x + step_x))
            ny = max(-2000, min(2000, base_y + step_y))
            updates = {
                "overlay_anchor": "manual",
                "overlay_offset_x": nx,
                "overlay_offset_y": ny,
            }
        else:
            nx = max(-2000, min(2000,
                                self._ov_int("overlay_offset_x", 0) + step_x))
            ny = max(-2000, min(2000,
                                self._ov_int("overlay_offset_y", -12) + step_y))
            updates = {
                "overlay_offset_x": nx,
                "overlay_offset_y": ny,
            }
        self._write_overlay_placement(position=updates)
        return True

    def _update_overlay_overlap(self) -> None:
        self._overlay_overlap = False if getattr(self, "_overlap_muted", False) else self._compute_overlap()
        self._app_overlap = False if getattr(self, "_app_overlap_muted", False) else self._compute_app_overlap()
        self.stateChanged.emit()

    def _unmute_overlap(self) -> None:
        self._overlap_muted = False
        self._app_overlap_muted = False

    def _overlay_screen(self, *, anchor: str | None = None,
                        ox: int | None = None, oy: int | None = None):
        """Screen holding the overlay (manual point or capture region, else primary).

        Honors an explicit `overlay_monitor` name when it matches a Qt
        screen; otherwise falls back to the target point / region screen
        like the layer-shell child does for `monitor: auto`.
        """
        from PySide6.QtGui import QGuiApplication
        try:
            wanted = str(self._ov("overlay_monitor", "auto") or "auto")
        except Exception:
            wanted = "auto"
        if wanted and wanted != "auto":
            try:
                for s in QGuiApplication.screens() or []:
                    parts = []
                    for meth in ("name", "model", "manufacturer"):
                        try:
                            parts.append(str(getattr(s, meth)() or ""))
                        except Exception:
                            pass
                    if wanted.lower() in " ".join(parts).lower():
                        return s
            except Exception:
                pass
        r = self.profile.region
        screen = None
        eff_anchor = anchor if anchor is not None else self._ov_str("overlay_anchor", "above")
        if eff_anchor == "manual":
            eff_ox = ox if ox is not None else self._ov_int("overlay_offset_x", 0)
            eff_oy = oy if oy is not None else self._ov_int("overlay_offset_y", 0)
            try:
                from PySide6.QtCore import QPoint
                screen = QGuiApplication.screenAt(QPoint(r.x + eff_ox, r.y + eff_oy))
            except Exception:
                screen = None
        if screen is None:
            try:
                from PySide6.QtCore import QPoint
                if r.valid():
                    screen = QGuiApplication.screenAt(
                        QPoint(r.x + r.w // 2, r.y + r.h // 2))
            except Exception:
                screen = None
        if screen is None:
            try:
                screen = QGuiApplication.primaryScreen()
            except Exception:
                screen = None
        return screen

    def _overlay_rect_estimate(self, *, overrides: dict | None = None) -> tuple[int, int, int, int]:
        """Estimated overlay plate rect, mirroring overlay_layer.apply_geometry.

        The layer-shell child centers the plate on the monitor for the
        above/below/top/bottom anchors (LEFT+RIGHT margins) — only manual
        anchors the plate at the region origin. The old math used
        x = region.x for every anchor, so a left-side region always
        "overlapped" a centered plate that was actually elsewhere.
        """
        from PySide6.QtGui import QGuiApplication
        r = self.profile.region
        ov_map = overrides or {}
        anchor = (str(ov_map["overlay_anchor"]) if "overlay_anchor" in ov_map
                  else (self._ov_str("overlay_anchor", "above") or "above"))
        try:
            ox = int(ov_map["overlay_offset_x"]) if "overlay_offset_x" in ov_map else self._ov_int("overlay_offset_x", 0)
        except (TypeError, ValueError):
            ox = 0
        try:
            oy = int(ov_map["overlay_offset_y"]) if "overlay_offset_y" in ov_map else self._ov_int("overlay_offset_y", 0)
        except (TypeError, ValueError):
            oy = 0
        screen = self._overlay_screen(anchor=anchor, ox=ox, oy=oy)
        if screen is not None:
            geo = screen.geometry()
            gx, gy, gw, gh = (int(geo.x()), int(geo.y()),
                              int(geo.width()), int(geo.height()))
        else:
            try:
                s0 = QGuiApplication.primaryScreen()
                if s0 is not None:
                    geo = s0.geometry()
                    gx, gy, gw, gh = (int(geo.x()), int(geo.y()),
                                      int(geo.width()), int(geo.height()))
                else:
                    gx, gy, gw, gh = 0, 0, 1280, 720
            except Exception:
                gx, gy, gw, gh = 0, 0, 1280, 720
        max_lines = max(1, self._ov_int("overlay_max_lines", 4))
        font_pt = max(8, self._ov_int("overlay_font_pt", 14))
        max_w = max(10, self._ov_int("overlay_max_width_pct", 60))
        h = max(48, int(max_lines * font_pt * 1.5 + 24))
        w = max(320, int(gw * max_w / 100))
        if anchor in ("above", "below", "top", "bottom"):
            # Centered plate: matches the child's LEFT+RIGHT margin layout.
            # Note the child's above/bottom margins hang off the bottom edge,
            # so +oy moves the plate up there (margin semantics), unlike the
            # top-anchored cases. Mirror that here so the estimate tracks
            # the real surface.
            x = gx + max(0, (gw - w) // 2)
            if anchor == "above":
                y = r.y - h - 12 - oy
            elif anchor == "below":
                y = r.y + r.h + 12 + oy
            elif anchor == "top":
                y = gy + 24 + oy
            else:
                y = gy + gh - h - 24 - oy
        else:
            # Manual: plate origin follows the region origin (+ offsets),
            # clamped to the monitor bounds so it stays on screen.
            x = max(gx, min(r.x + ox, max(gx, gx + gw - w)))
            y = max(gy, min(r.y + oy, max(gy, gy + gh - h)))
        return (int(x), int(y), int(w), int(h))

    def _compute_app_overlap(self) -> bool:
        """True when the capture region covers one of Crescent's own windows.

        Catching our own UI (Live page strings like "Pipeline" or the
        transcript hint) produces the classic self-capture loop: OCR reads
        our labels, the chain passes them through, and the garbage lands in
        history. The click-through overlay widget is excluded — only real
        app windows count.

        On Wayland this check is disabled: the compositor owns window
        positions and Qt's frameGeometry() carries no global coordinates
        (typically (0,0)), so every region near the origin "intersects"
        Crescent even when tiled elsewhere — the niri false positive.
        """
        try:
            if bool(getattr(self, "_wayland", False)):
                return False
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QGuiApplication
            regs = [(r.x, r.y, r.w, r.h) for r in self.profile.all_regions()]
            if not any(w > 10 and h > 10 for _, _, w, h in regs):
                return False
            for win in QGuiApplication.topLevelWindows():
                try:
                    if not win.isVisible():
                        continue
                    if bool(win.flags() & Qt.WindowTransparentForInput):
                        continue
                    g = win.frameGeometry()
                except Exception:
                    continue
                for x, y, w, h in regs:
                    iw = min(g.x() + g.width(), x + w) - max(g.x(), x)
                    ih = min(g.y() + g.height(), y + h) - max(g.y(), y)
                    if iw > 8 and ih > 8:
                        return True
            return False
        except Exception:
            return False

    def _compute_overlap(self) -> bool:
        try:
            r = self.profile.region
            if not r.valid():
                return False
            # A hidden overlay cannot be OCR'd — never warn for it.
            if not getattr(self, "_overlay_visible", False):
                return False
            x, y, w, h = self._overlay_rect_estimate()
            # Touching edges are fine; require a real intersection so a
            # 1px graze doesn't nag.
            iw = min(x + w, r.x + r.w) - max(x, r.x)
            ih = min(y + h, r.y + r.h) - max(y, r.y)
            return bool(iw > 8 and ih > 8)
        except Exception:
            return False

    # ==================================================================
    # Diagnostics
    # ==================================================================
    def _capability_inputs(self) -> dict:
        """Snapshot config/state scalars on the GUI thread for the worker."""
        try:
            qpa = str(QGuiApplication.platformName() or "").strip().lower()
        except Exception:
            qpa = str(os.environ.get("QT_QPA_PLATFORM") or "").split(";")[0].strip().lower()
        data = {
            "wayland": bool(self._wayland),
            "has_display": bool(
                qpa not in ("offscreen", "minimal", "vnc")
                and (os.environ.get("DISPLAY")
                     or os.environ.get("WAYLAND_DISPLAY"))),
            "portal_available": bool(self._portal_available),
            "screenshot_available": False,
            "grim": None,
            "slurp": None,
            "layer_shell": bool(self._layer_shell),
            "rapid_ok": False,
            "manga_ok": False,
            "tess_ok": False,
            "onnx_detail": "Not available",
            "monitors": [],
            "monitor_labels": list(self._monitors_cache),
            "mss_detail": "Not available",
            "ocrspace_key": bool(getattr(self.cfg, "ocrspace_api_key", "")),
            "gvision_key": bool(getattr(self.cfg, "gvision_api_key", "")),
            "argos_available": bool(self._argos_available),
            "argos_status": str(self._argos_status or ""),
            "argos_error": str(self._argos_error or ""),
            "argos_ok": bool(self._argos_available),
            "argos_installed_count": len(self._argos_installed_pairs),
            "tts_engines": list(self._tts_engines),
            "tts_available_engines": list(self._tts_available_engines),
            "tts_optional": dict(self._tts_optional or {}),
            "piper_available": bool(self._piper_available),
            "edge_available": bool(
                "edge-tts" in (self._tts_available_engines or [])),
            "piper_hint": str(
                ((self._tts_optional or {}).get("piper") or {}).get("error")
                or ""),
            "edge_hint": str(
                ((self._tts_optional or {}).get("edge-tts") or {}).get("error")
                or ""),
            "hook_lunahook_dir": str(getattr(self.cfg, "hook_lunahook_dir", "") or ""),
            "hook_textractor_dir": str(getattr(self.cfg, "hook_textractor_dir", "") or ""),
            "hook_setup_report": dict(self._hook_setup_report or {}),
            "dict_jmdict_path": str(getattr(self.cfg, "dict_jmdict_path", "") or ""),
            "dict_source": str(getattr(self.cfg, "dict_source", "auto") or "auto"),
            "dict_status": dict(self._dict_status or {}),
            "dict_caps": self._dict_capability_entries() if self._dict_status else [],
            "preload_lib": None,
            "frida_ok": False,
            "wine_bin": None,
            "cc": None,
            "ptrace": None,
        }
        # Reuse the last off-thread probe results so the immediate snapshot
        # does not flicker while the worker refresh is in flight.
        for key in _CAPABILITY_PROBE_KEYS:
            if key in self._capability_probe_cache:
                data[key] = self._capability_probe_cache[key]
        if not data.get("monitor_labels"):
            data["monitor_labels"] = list(self._monitors_cache)
        return data

    def _capability_probe_context(self) -> dict:
        """Resolve probe callables/modules on the GUI thread exactly once."""
        ctx: dict = {}
        try:
            from ..hook.setup import build_hook_setup_report
            ctx["build_hook_setup_report"] = build_hook_setup_report
        except Exception:
            pass
        try:
            from ..capture.portal import find_typelib
            ctx["find_typelib"] = find_typelib
        except Exception:
            pass
        try:
            from ..capture.fallback import list_mss_monitors
            ctx["list_mss_monitors"] = list_mss_monitors
        except Exception:
            pass
        try:
            from ..capture.portal import diagnose as portal_diagnose
            ctx["portal_diagnose"] = portal_diagnose
        except Exception:
            pass
        try:
            from ..capture.screenshot import screenshot_available
            ctx["screenshot_available"] = screenshot_available
        except Exception:
            pass
        try:
            from ..translate.argos import diagnostics as argos_diag
            ctx["argos_diag"] = argos_diag
        except Exception:
            pass
        try:
            import importlib
            ctx["tts_speak_mod"] = importlib.import_module("crescent.tts.speak")
            ctx["tts_voices_mod"] = importlib.import_module("crescent.tts.voices")
        except Exception:
            pass
        try:
            from ..dict import service as dict_service
            ctx["dict_service"] = dict_service
        except Exception:
            pass
        try:
            from ..hook.frida_backend import read_ptrace_scope
            ctx["read_ptrace_scope"] = read_ptrace_scope
        except Exception:
            pass
        try:
            from ..hook.preload_backend import find_preload_library
            ctx["find_preload_library"] = find_preload_library
        except Exception:
            pass
        return ctx

    def _cached_capability_data(self) -> dict:
        data = self._capability_inputs()
        if not data["dict_caps"]:
            try:
                from ..dict import service as dict_service
                data["dict_caps"] = list(dict_service.capabilities_from_status({
                    "source": data["dict_source"],
                    "jmdict": {"available": False, "entries": None},
                    "yomitan": {"count": 0, "dictionaries": []},
                    "tokenizer": {"available": False, "hint": ""},
                }))
            except Exception:
                data["dict_caps"] = []
        data["capabilities"] = _compose_capability_entries(data)
        return data

    def _apply_capability_data(self, data: dict) -> None:
        data = dict(data or {})
        if "portal_diagnosis" in data:
            self._portal_diagnosis = dict(data.get("portal_diagnosis") or {})
        self._layer_shell = bool(data.get("layer_shell"))
        self._ocr_available = bool(
            data.get("rapid_ok") or data.get("manga_ok") or data.get("tess_ok"))
        labels = list(data.get("monitor_labels") or [])
        if not labels:
            try:
                for s in QGuiApplication.screens() or []:
                    label = str(s.model() or s.name() or "").strip()
                    if label and label not in labels:
                        labels.append(label)
            except Exception:
                pass
        self._monitors_cache = labels
        if "tts_engines" in data:
            self._tts_engines = list(data.get("tts_engines") or [])
            self._tts_available_engines = list(
                data.get("tts_available_engines") or [])
            self._tts_optional = dict(data.get("tts_optional") or {})
            self._piper_available = bool(data.get("piper_available"))
        if isinstance(data.get("hook_setup_report"), dict):
            self._hook_setup_report = dict(data["hook_setup_report"])
        if isinstance(data.get("dict_status"), dict) and data["dict_status"]:
            self._dict_status = dict(data["dict_status"])
        self._capabilities = list(data.get("capabilities") or [])
        # Keep the Argos entry in sync with the latest live list/state rather
        # than overwriting newer runtime state from a stale probe snapshot.
        for idx, cap in enumerate(self._capabilities):
            if isinstance(cap, dict) and cap.get("name") == "Argos Translate":
                argos_ok = bool(self._argos_available)
                count = len(self._argos_installed_pairs)
                self._capabilities[idx] = {
                    "name": "Argos Translate", "ok": argos_ok,
                    "tier": "optional",
                    "detail": ((f"Offline provider · {count} pair(s)" if count
                                else "Offline provider installed") if argos_ok
                               else "Not installed"),
                    "hint": ("" if argos_ok else (str(self._argos_error or "") or
                             "Optional offline provider: enable the Argos extra or Nix withArgos variant")),
                }
                break
        try:
            self._update_plugin_capability()
        except Exception:
            pass
        try:
            self._update_tm_capability()
        except Exception:
            pass
        try:
            self._replace_dict_capabilities()
        except Exception:
            pass
        try:
            self._diagnostics_report = self._build_report()
        except Exception:
            pass

    def _refresh_capabilities(self) -> None:
        """Refresh capabilities without blocking the GUI thread.

        A cheap cached snapshot is applied immediately (so onboarding/QML
        always has real entries synchronously), while slow optional probes
        (portal GStreamer init, OCR availability, monitor scan, dictionary
        files, process/hook tools) run on a daemon thread. Results are queued
        back to the GUI thread and dropped when a newer refresh superseded
        them or the controller shut down.
        """
        if self._shutdown_done:
            return
        self._capabilities_generation += 1
        generation = self._capabilities_generation
        try:
            self._apply_capability_data(self._cached_capability_data())
        except Exception:
            pass
        inputs = self._capability_inputs()
        ctx = self._capability_probe_context()
        self._run_background(
            "capabilities", lambda: _probe_capabilities_worker(inputs, ctx),
            on_ok=self._on_capabilities_probed,
            on_error=lambda _msg: None,
            guard=lambda: generation == self._capabilities_generation,
            name="crescent-capabilities",
        )

    def _on_capabilities_probed(self, data: dict) -> None:
        if self._shutdown_done:
            return
        if isinstance(data, dict):
            self._capability_probe_cache = {
                key: data[key]
                for key in _CAPABILITY_PROBE_KEYS
                if key in data
            }
        self._apply_capability_data(data)
        self.stateChanged.emit()

    def _build_report(self) -> str:
        try:
            qt_platform = QGuiApplication.platformName()
        except Exception:
            qt_platform = "unknown"
        r = self.profile.region
        lines = [
            f"Crescent {__version__} (build {os.environ.get('CRESCENT_BUILD_ID', 'dev')})",
            f"Platform: {platform.platform()}",
            f"Python: {sys.version.split()[0]}",
            f"Qt platform: {qt_platform}",
            f"Session: {'wayland' if self._wayland else 'x11'}",
            f"Desktop: {os.environ.get('XDG_CURRENT_DESKTOP', 'unknown')}",
            f"Active profile: {self.profile.name} (region={r.x},{r.y} {r.w}x{r.h}, valid={r.valid()}, window_local={bool(getattr(self.profile, 'region_window_local', False))})",
            f"Portal pin: {self.portalSourceType or 'none'}" + (f" ({self.portalSourceTitle})" if self.portalSourceTitle else ""),
            f"Configured: capture={self.cfg.capture_backend}, ocr={self.cfg.ocr_engine}, mode={self._auto_mode()}",
            f"Capture backend: {self._capture_backend or 'not run'}",
            f"OCR engine: {self._ocr_engine or 'not run'}",
            f"Overlay: {self._overlay_backend}",
            f"Local API: {'running' if self.networkRunning else 'stopped'}",
            f"Ollama: {self.cfg.ollama_host} · {self.cfg.ollama_model} ({self._ollama_status})",
            "",
            "Capabilities:",
        ]
        for cap in self._capabilities:
            lines.append(f"  [{'ok' if cap['ok'] else '--'}] {cap['name']}: {cap['detail']}")
        hook_setup = self._hook_setup_report or {}
        if hook_setup:
            lines.append("")
            lines.append("Hook setup:")
            lines.append(
                f"  Flatpak sandbox: {'yes' if hook_setup.get('flatpak') else 'no'}")
            sandbox_caps = hook_setup.get("sandbox_capabilities") or {}
            if hook_setup.get("flatpak"):
                helper_ready = bool(sandbox_caps.get("host_helper_ready"))
                helper_available = bool(sandbox_caps.get("host_helper_available"))
                if helper_ready:
                    lines.append("  Host hook helper: ready via flatpak-spawn --host")
                elif helper_available:
                    lines.append(
                        "  Host hook helper: present (flatpak-spawn unavailable)")
                else:
                    lines.append("  Host hook helper: unavailable (use host/Nix fallback)")
                if sandbox_caps.get("host_helper_path"):
                    lines.append(
                        f"  Host helper path: {sandbox_caps.get('host_helper_path')}")
                if sandbox_caps.get("host_helper_command"):
                    lines.append(
                        f"  Host helper command: {sandbox_caps.get('host_helper_command')}")
                nix_fallback = sandbox_caps.get("nix_fallback") or {}
                if nix_fallback:
                    lines.append(
                        "  Nix fallback: "
                        f"{nix_fallback.get('run', '')} · "
                        f"{nix_fallback.get('install', '')}")
                for guidance_line in str(
                        hook_setup.get("flatpak_guidance_text") or "").splitlines():
                    lines.append(f"  {guidance_line}")
            for label, key in (("LunaHook", "lunahook"),
                               ("TextractorCLI", "textractor")):
                item = hook_setup.get(key) or {}
                if item.get("usable"):
                    state = "ready"
                elif item.get("ok"):
                    state = "files present (Wine unavailable)"
                else:
                    state = "missing or invalid"
                if hook_setup.get("flatpak") and item.get("ok"):
                    state += " (blocked in Flatpak)"
                lines.append(f"  {label}: {state}")
                missing = item.get("missing") or []
                if missing:
                    lines.append("    missing: " + ", ".join(str(p) for p in missing))
                for issue in item.get("issues") or []:
                    detail = issue.get("detail") if isinstance(issue, dict) else str(issue)
                    if detail:
                        lines.append(f"    issue: {detail}")
            bundled = hook_setup.get("bundled_bridge") or {}
            if bundled:
                lines.append(
                    "  Bundled bridge: "
                    + ", ".join(f"{k}={v}" for k, v in sorted(bundled.items())))
        lines.append("")
        try:
            tm_stats = self.translation_memory.stats()
            tm_line = (
                f"Translation memory: {tm_stats.get('entries', 0)} entries · "
                f"{tm_stats.get('path', '')}")
            if tm_stats.get("hits") or tm_stats.get("lookups"):
                tm_line += (
                    f" · {tm_stats.get('hits', 0)}/"
                    f"{tm_stats.get('lookups', 0)} hits")
            if tm_stats.get("load_error"):
                tm_line += f" · load error: {tm_stats.get('load_error')}"
            lines.append(tm_line)
        except Exception:
            pass
        try:
            tts_engines = list(self._tts_engines or [])
            optional = self._tts_optional or {}
            piper_ok = bool((optional.get("piper") or {}).get("available"))
            edge_ok = bool((optional.get("edge-tts") or {}).get("available"))
            lines.append(
                "TTS: engines=" + (", ".join(tts_engines) or "none")
                + f", piper={'ready' if piper_ok else 'missing'}"
                + f", edge-tts={'ready' if edge_ok else 'missing'}"
                + f", voices={len(self._tts_voices)}"
                + f", piper_voices={len(self._piper_voices)}"
            )
        except Exception:
            pass
        try:
            dict_snap = self._dict_status or {}
            jm = dict_snap.get("jmdict") or {}
            ym = dict_snap.get("yomitan") or {}
            tk = dict_snap.get("tokenizer") or {}
            jm_state = ("ready" if jm.get("available") else "not installed")
            if jm.get("entries") is not None:
                jm_state += f" ({jm.get('entries')} entries)"
            lines.append(
                f"Dictionary: source={self.dictSource}, JMdict={jm_state}, "
                f"Yomitan={int(ym.get('count') or 0)}, "
                f"tokenizer={'ready' if tk.get('available') else 'unavailable'}")
        except Exception:
            pass
        lines.append("Translators: " + ", ".join(self._providers.enabledNames))
        try:
            provider_instances = self.cfg.effective_providers()
        except Exception:
            provider_instances = []
        if provider_instances:
            labels = []
            for p in provider_instances:
                state = "" if p.enabled else " (disabled)"
                model_part = f":{p.model}" if p.model else ""
                labels.append(
                    f"{p.name}[{p.type}{model_part}{state}] "
                    f"keys={len(p.keys or [])}")
            lines.append("Provider instances: " + ", ".join(labels))
        active_entries = self._active_chain_entries()
        if active_entries:
            lines.append("Active chain (applied):")
            for entry in active_entries:
                detail = str(entry.get("type") or "")
                model = str(entry.get("model") or "")
                if model:
                    detail = f"{detail} · {model}" if detail else model
                lines.append(
                    f"  {entry.get('position')}. {entry.get('name')}"
                    f" [{detail}]")
        else:
            lines.append("Active chain (applied): (none)")
        if self._settings.dirty:
            lines.append("Settings draft: unsaved changes (not applied)")
        try:
            provider_warnings = list(self.cfg.provider_diagnostics)
        except Exception:
            provider_warnings = []
        if provider_warnings:
            lines.append("Provider migration/fallback warnings:")
            for warning in provider_warnings[:20]:
                lines.append(f"  - {warning}")
        if self._provider_test_results:
            lines.append("Provider test results:")
            for test_name in sorted(self._provider_test_results):
                result = self._provider_test_results.get(test_name) or {}
                detail = self._redact_provider_secrets(result.get("detail", ""))
                lines.append(
                    f"  {test_name}: {result.get('status', 'unknown')}"
                    + (f" — {detail}" if detail else ""))
        cache = self._cache_stats or {}
        lines.append(
            "Translation cache: "
            f"enabled={bool(cache.get('enabled'))}, "
            f"status={cache.get('status', 'unknown')}, "
            f"memory={int(cache.get('memory_entries') or 0)}/"
            f"{int(cache.get('memory_limit') or 0)}, "
            f"disk_entries={cache.get('disk_entries')}, "
            f"disk_bytes={int(cache.get('disk_bytes') or 0)}, "
            f"hits={int(cache.get('hits') or 0)}, "
            f"misses={int(cache.get('misses') or 0)}")
        argos_pairs = ", ".join(
            str(pair.get("pair") or "") for pair in self._argos_installed_pairs
            if isinstance(pair, dict)) or "none"
        argos_line = (
            f"Argos Translate: available={bool(self._argos_available)}, "
            f"status={self._argos_status}, installed_pairs={argos_pairs}")
        if self._argos_error:
            argos_line += f", error={self._redact_provider_secrets(self._argos_error)}"
        lines.append(argos_line)
        saved_plugins = _normalize_enabled_plugin_ids(
            getattr(self.cfg, "enabled_plugins", []) or [])
        lines.append(
            "Translator plugins: "
            f"enabled={','.join(saved_plugins) if saved_plugins else 'none'}, "
            f"installed={len(self._plugins_entries)}")
        for entry in self._plugins_entries[:20]:
            status = str(entry.get("status") or "unknown")
            line = (f"  - {self._redact_provider_secrets(str(entry.get('id', '')))}"
                    f" [{status}] loaded={bool(entry.get('loaded'))} "
                    f"translators={int(entry.get('translatorCount') or 0)}")
            error = str(entry.get("error") or "")
            if error:
                line += f" — {self._redact_provider_secrets(error)}"
            lines.append(line)
        if self._self_test:
            lines.append("")
            lines.append("Last self-test:")
            for stage_name in ("pipeline", "capture", "ocr", "translate"):
                res = self._self_test.get(stage_name)
                if not res:
                    continue
                status = "skipped" if res.get("skipped") else ("ok" if res.get("ok") else "fail")
                lines.append(f"  [{status}] {stage_name} ({res.get('ms', 0)} ms): {res.get('detail', '')}")
        if self._error_log:
            lines.append("")
            lines.append("Recent errors:")
            for t, stage, msg in self._error_log[-8:]:
                lines.append(f"  {time.strftime('%H:%M:%S', time.localtime(t))} [{stage}] {msg}")
        return "\n".join(lines)

    def _set_error(self, message: str) -> None:
        self._error_text = message or ""
        if message:
            self._error_log.append((time.time(), self._stage, message))
            del self._error_log[:-50]
            self._diagnostics_report = self._build_report()

    def _reset_context(self) -> None:
        self._context = []
        self.stateChanged.emit()

    # -- provider for the QML image provider ---------------------------
    def capture_image(self):
        with self._capture_lock:
            if self._pending_capture is not None and self._capture_image is None:
                png, w, h = self._pending_capture
                self._pending_capture = None
                self._last_capture_png = png
                self._capture_w = w
                self._capture_h = h
            if self._capture_image is not None:
                return self._capture_image
            png = self._last_capture_png
            rev = self._capture_revision
        if not png:
            return None
        try:
            from PySide6.QtGui import QImage
            img = QImage.fromData(png)
        except Exception:
            return None
        with self._capture_lock:
            if self._capture_revision == rev and self._capture_image is None:
                self._capture_image = img
                self._capture_image_rev = rev
            return self._capture_image or img
