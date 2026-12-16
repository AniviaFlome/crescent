"""QML application bootstrap."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from threading import Thread

from .. import APP_ID
from ..logging_setup import install_exception_hooks, setup_logging

# Explicit render backend override: "software" forces Qt Quick's software
# scene graph, "gpu" / "rhi" forces Qt's hardware RHI path.  Unset/"auto"
# uses the platform heuristics below.
RENDER_BACKEND_ENV = "CRESCENT_RENDER_BACKEND"
_CI_ENV_KEYS = (
    "CI", "GITHUB_ACTIONS", "GITLAB_CI", "BUILDKITE", "TF_BUILD",
    "JENKINS_URL", "CRESCENT_CI",
)
_SOFTWARE_VALUES = ("software", "sw", "cpu", "1", "true", "yes")
_GPU_VALUES = ("gpu", "rhi", "hardware", "opengl", "vulkan", "metal",
               "d3d11", "0", "false", "no")


def _qpa_platforms(env) -> list[str]:
    raw = str(env.get("QT_QPA_PLATFORM") or "").strip().lower()
    return [part.strip() for part in raw.split(";") if part.strip()]


def _wayland_socket_ready(env) -> bool:
    """True when WAYLAND_DISPLAY points at a live, listening Wayland socket.

    A missing or stale socket file (e.g. a crashed compositor or leaked
    WAYLAND_DISPLAY from another session) must not make the app believe it is
    running on Wayland.  A filesystem socket inode alone is not enough: we
    attempt a short non-destructive connect-and-close probe.  If no runtime
    dir is present we cannot inspect the path, so preserve the historical
    heuristic and trust the variable.
    """
    name = str(env.get("WAYLAND_DISPLAY") or "").strip()
    if not name:
        return False
    path = Path(name)
    if not path.is_absolute():
        runtime = str(env.get("XDG_RUNTIME_DIR") or "").strip()
        if not runtime:
            return True
        path = Path(runtime) / name
    try:
        import socket
        import stat

        if not stat.S_ISSOCK(os.stat(path).st_mode):
            return False
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.2)
            probe.connect(str(path))
        return True
    except OSError:
        return False


def _x11_extension_flags(display: str) -> tuple[bool, bool, bool] | None:
    """Return (glx, dri2, dri3) advertised by an X display, or None."""
    try:
        import ctypes
        import ctypes.util

        lib_name = ctypes.util.find_library("X11") or "libX11.so.6"
        try:
            lib = ctypes.CDLL(lib_name)
        except OSError:
            lib = ctypes.CDLL("libX11.so.6")
    except Exception:
        return None
    try:
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        lib.XCloseDisplay.restype = ctypes.c_int
        lib.XQueryExtension.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
        ]
        lib.XQueryExtension.restype = ctypes.c_int
        raw_display = display.encode("utf-8", "surrogateescape")
        handle = lib.XOpenDisplay(raw_display)
        if not handle:
            return None
        try:
            def _has_extension(name: bytes) -> bool:
                op = ctypes.c_int()
                ev = ctypes.c_int()
                err = ctypes.c_int()
                return bool(lib.XQueryExtension(
                    handle, name, ctypes.byref(op),
                    ctypes.byref(ev), ctypes.byref(err)))

            return (
                _has_extension(b"GLX"),
                _has_extension(b"DRI2"),
                _has_extension(b"DRI3"),
            )
        finally:
            lib.XCloseDisplay(handle)
    except Exception:
        return None


def _x11_extensions_are_software_only(
        flags: tuple[bool, bool, bool] | None) -> bool:
    """Classify X11 GLX/DRI flags as virtual/software-only vs hardware."""
    if flags is None:
        return False
    glx, dri2, dri3 = flags
    if not glx:
        return True
    # Xvfb/Xdummy advertise GLX (often software-only GLX) but do not expose
    # DRI2/DRI3 kernel-backed acceleration.
    return not (dri2 or dri3)


def _x11_display_is_software_only(env=None) -> bool:
    """Detect virtual/no-GPU X11 displays (Xvfb/Xdummy, no DRI acceleration).

    Qt 6.10's GLX integration aborts the process when an X server has GLX but
    no matching FBConfig (a common Xvfb workspace setup).  On such displays
    the software Qt Quick backend is the only safe choice.  Returns False for
    real hardware X11/Wayland sessions and for unreadable/absent displays so
    normal GPU/RHI behavior is unchanged.
    """
    env = os.environ if env is None else env
    display = str(env.get("DISPLAY") or "").strip()
    if not display:
        return False
    return _x11_extensions_are_software_only(_x11_extension_flags(display))


def _effective_qpa_platform(env, platforms: list[str] | None = None) -> str:
    """Return the first available platform in Qt's ordered fallback list."""
    platforms = _qpa_platforms(env) if platforms is None else list(platforms)
    if not platforms:
        if _wayland_socket_ready(env):
            return "wayland"
        if str(env.get("DISPLAY") or "").strip():
            return "xcb"
        return ""
    wayland_ready: bool | None = None
    for platform in platforms:
        if platform in ("xcb", "x11"):
            if str(env.get("DISPLAY") or "").strip():
                return "xcb"
        elif platform.startswith("wayland"):
            if wayland_ready is None:
                wayland_ready = _wayland_socket_ready(env)
            if wayland_ready:
                return "wayland"
        elif platform in ("offscreen", "minimal", "vnc"):
            return platform
        else:
            return platform
    return platforms[0]


def _use_x11_platform(env, platforms: list[str] | None = None) -> bool:
    """True when the first available Qt platform plugin will be X11."""
    return _effective_qpa_platform(env, platforms) in ("xcb", "x11")


def select_quick_backend(env=None, *, headless: bool = False) -> str | None:
    """Choose the Qt Quick scene-graph backend for the current environment.

    Returns ``"software"`` when software rendering should be used, or ``None``
    to leave Qt's GPU/RHI default untouched.  Hardware RHI is the default for
    normal GUI sessions; offscreen/CI/headless sessions stay deterministic
    with software rendering.  An explicit ``CRESCENT_RENDER_BACKEND`` (or an
    already-exported ``QT_QUICK_BACKEND``) wins over every heuristic.
    """
    env = os.environ if env is None else env
    override = str(env.get(RENDER_BACKEND_ENV) or "").strip().lower()
    if override and override != "auto":
        if override in _SOFTWARE_VALUES:
            return "software"
        if override in _GPU_VALUES:
            return None
    existing = str(env.get("QT_QUICK_BACKEND") or "").strip()
    if existing:
        return existing
    platforms = _qpa_platforms(env)
    platform = _effective_qpa_platform(env, platforms)
    if (headless or platform in ("offscreen", "minimal", "vnc")
            or platform.startswith("offscreen")):
        return "software"
    if any(str(env.get(key) or "").strip() for key in _CI_ENV_KEYS):
        return "software"
    if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
        return "software"
    if str(env.get("LIBGL_ALWAYS_SOFTWARE") or "").strip().lower() in (
            "1", "true", "yes"):
        return "software"
    if _use_x11_platform(env, platforms) and _x11_display_is_software_only(env):
        # Virtual/no-GPU X11 display: GPU/RHI would abort in Qt's GLX init.
        return "software"
    # GPU/RHI default: do not force software on a real desktop session.
    return None


def apply_render_environment(env=None, *, headless: bool = False) -> str | None:
    """Apply :func:`select_quick_backend` to the process environment.

    Only sets ``QT_QUICK_BACKEND`` when software rendering is selected and no
    explicit value was already provided.  Returns the selected backend
    (``"software"`` or ``None`` for Qt's GPU/RHI default).
    """
    env = os.environ if env is None else env
    platforms = _qpa_platforms(env)
    # A stale/leaked WAYLAND_DISPLAY (or the packaged "wayland;xcb" default
    # with no usable Wayland socket) should settle directly on xcb instead of
    # letting Qt attempt a dead Wayland plugin first.
    if (str(env.get("DISPLAY") or "").strip()
            and not _wayland_socket_ready(env)):
        if not platforms and env.get("WAYLAND_DISPLAY"):
            env["QT_QPA_PLATFORM"] = "xcb"
        else:
            first_wayland = next((
                i for i, p in enumerate(platforms)
                if p.startswith("wayland")), None)
            first_x11 = next((
                i for i, p in enumerate(platforms)
                if p in ("xcb", "x11")), None)
            if (first_wayland is not None and first_x11 is not None
                    and first_wayland < first_x11):
                env["QT_QPA_PLATFORM"] = "xcb"
    override = str(env.get(RENDER_BACKEND_ENV) or "").strip().lower()
    selected = select_quick_backend(env, headless=headless)
    if override and override != "auto" and override in _GPU_VALUES:
        # An explicit GPU override wins even over an ambient software Qt var.
        env.pop("QT_QUICK_BACKEND", None)
    elif selected == "software":
        env["QT_QUICK_BACKEND"] = "software"
    return selected


def _desktop_exec() -> str:
    """Return an Exec= command that host xdg-desktop-portal can resolve.

    GLib's GDesktopAppInfo returns NULL if the executable in Exec= is neither
    an existing absolute path nor on the host $PATH, which causes
    org.freedesktop.host.portal.Registry.Register to reject the app_id.
    """
    appimage = (os.environ.get("APPIMAGE") or "").strip()
    if appimage and Path(appimage).is_file():
        return f'"{appimage}"' if " " in appimage else appimage
    which = shutil.which("crescent")
    if which:
        return f'"{which}"' if " " in which else which
    # Nix/installed wrapper invoked directly (e.g. ./result/bin/crescent).
    argv0 = (sys.argv[0] if sys.argv else "").strip()
    if argv0 and not argv0.endswith(".py"):
        cand = Path(argv0)
        if cand.is_file() and os.access(cand, os.X_OK):
            s = str(cand.resolve())
            return f'"{s}"' if " " in s else s
    # Dev checkout: point at scripts/run.sh so the host daemon sees a real file.
    repo_run = Path(__file__).resolve().parents[3] / "scripts" / "run.sh"
    if repo_run.is_file() and os.access(repo_run, os.X_OK):
        s = str(repo_run)
        return f'"{s}"' if " " in s else s
    exe = sys.executable or "python3"
    q_exe = f'"{exe}"' if " " in exe else exe
    return f"{q_exe} -m crescent"


def _desktop_entry_text(exec_cmd: str | None = None) -> str:
    exe = exec_cmd or _desktop_exec()
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Crescent\n"
        "GenericName=Game Translator\n"
        "Comment=Linux LunaTranslator alternative (OCR-first)\n"
        f"Exec={exe}\n"
        "Icon=crescent\n"
        "Terminal=false\n"
        "Categories=Utility;Game;\n"
        "Keywords=translate;translator;OCR;game;visual novel;overlay;LunaTranslator;\n"
        f"StartupWMClass={APP_ID}\n"
        "StartupNotify=true\n"
        "X-Crescent-Owned=true\n"
        "Actions=CaptureOnce;ToggleOverlay;\n"
        "\n"
        "[Desktop Action CaptureOnce]\n"
        "Name=Capture and translate once\n"
        f"Exec={exe} --ocr-once\n"
        "\n"
        "[Desktop Action ToggleOverlay]\n"
        "Name=Toggle overlay\n"
        f"Exec={exe} --toggle-overlay\n"
    )


def _package_desktop_entry_exists() -> bool:
    """True when an installed package already provides our desktop entry."""
    dirs = [p for p in (os.environ.get("XDG_DATA_DIRS") or "").split(":") if p]
    default_dirs = ["/usr/local/share", "/usr/share"]
    rel = Path("applications") / f"{APP_ID}.desktop"
    seen: set[str] = set()
    for raw in [*dirs, *default_dirs]:
        if raw in seen:
            continue
        seen.add(raw)
        try:
            if (Path(raw) / rel).is_file():
                return True
        except OSError:
            continue
    return False


def _ensure_user_desktop_file() -> None:
    """Install a user desktop entry only when no packaged entry exists.

    xdg-desktop-portal resolves app ids through a host-visible .desktop file.
    Package installs (Nix, Flatpak, distro packages) already ship the shared
    entry; in that case we must not shadow it with a hand-written user file.
    Dev checkouts and loose launches still get an owned entry so portal
    registration works. Foreign user entries are never clobbered.
    """
    try:
        if _package_desktop_entry_exists():
            return
        entry = _desktop_entry_text()
        target = Path.home() / ".local" / "share" / "applications" / f"{APP_ID}.desktop"
        try:
            if target.is_file() and target.read_text(encoding="utf-8") == entry:
                return
        except OSError:
            pass
        existing = ""
        try:
            if target.is_file():
                existing = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            existing = ""
        owned = (
            "X-Crescent-Owned=true" in existing
            or f"StartupWMClass={APP_ID}" in existing
            or "crescent" in existing.lower()
        )
        if existing and not owned:
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(entry, encoding="utf-8")
    except Exception:
        pass


def _hush_portal_services_warning() -> None:
    """Hide harmless Qt Wayland/portal startup and focus warnings.

    - qt.qpa.services: Qt's platform-services integration calls RegisterClient
      on startup; Crescent's own portal D-Bus calls are unaffected.
    - qt.qpa.wayland.textinput: QtWayland emits noisy disableSurface warnings
      when popups/fields lose focus under Wayland compositors.
    """
    rules = (
        "qt.qpa.services.warning=false",
        "qt.qpa.wayland.textinput.warning=false",
    )
    try:
        from PySide6.QtCore import QLoggingCategory
        QLoggingCategory.setFilterRules("\n".join(rules))
    except Exception:
        pass
    try:
        prev = os.environ.get("QT_LOGGING_RULES", "")
        parts = [p for p in prev.split(";") if p]
        for rule in rules:
            if rule not in parts:
                parts.append(rule)
        os.environ["QT_LOGGING_RULES"] = ";".join(parts)
    except Exception:
        pass


def _install_quit_signals(app) -> None:
    """Make Ctrl-C / SIGTERM actually quit the GUI.

    Qt's event loop blocks inside C++, so a plain Python `signal.signal`
    handler never runs while the window sits idle — Ctrl-C looked ignored and
    the app could only be killed with SIGKILL/SIGTERM. `set_wakeup_fd` makes
    the C-level handler write a byte that a QSocketNotifier picks up, so the
    signal wakes the loop and Python code runs for real.

    A second signal force-exits (a hung worker/portal teardown must not trap
    the user), and a watchdog does the same if the graceful path stalls.
    """
    import signal
    try:
        import socket
        import threading

        from PySide6.QtCore import QSocketNotifier
    except Exception:
        return
    try:
        rsock, wsock = socket.socketpair()
        rsock.setblocking(False)
        wsock.setblocking(False)
        signal.set_wakeup_fd(wsock.fileno())
    except Exception:
        return

    state = {"saw_signal": False}

    def _handler(_signum, _frame):
        # Actual work happens in the socket notifier below; this handler only
        # needs to exist so CPython writes the wakeup byte.
        pass

    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, _handler)
        except (OSError, ValueError):
            pass

    def _watchdog():
        # Graceful shutdown that never finishes is worse than a hard exit:
        # settings/history are already flushed by shutdown() long before.
        import time
        time.sleep(20.0)
        os._exit(130)

    notifier = QSocketNotifier(rsock.fileno(), QSocketNotifier.Type.Read, app)

    def _on_wakeup():
        try:
            rsock.recv(64)
        except Exception:
            pass
        if state["saw_signal"]:
            os._exit(130)          # second Ctrl-C: stop waiting
        state["saw_signal"] = True
        try:
            threading.Thread(target=_watchdog, daemon=True).start()
        except Exception:
            pass
        app.quit()
        return True

    notifier.activated.connect(_on_wakeup)
    # Keep the sockets and notifier alive for the process lifetime.
    app._crescent_quit_signals = (rsock, wsock, notifier)


# A first GUI instance binds its IPC socket before controller.start(), which
# can take seconds (overlay startup, portal waits).  A second launch finding
# that live socket should retry activation through this bounded grace instead
# of taking over the path or launching a duplicate GUI.
IPC_ACTIVATE_GRACE_SECONDS = 5.0
IPC_ACTIVATE_ATTEMPT_TIMEOUT = 0.25
IPC_ACTIVATE_RETRY_INTERVAL = 0.1


def _activate_existing_instance(*, grace_seconds: float | None = None,
                                attempt_timeout: float | None = None,
                                retry_interval: float | None = None,
                                clock=None, sleep=None) -> bool:
    """Retry ``activate`` until delivered or the bounded grace expires."""
    import time

    from ..ipc import send_command

    grace = (IPC_ACTIVATE_GRACE_SECONDS if grace_seconds is None
             else max(0.0, grace_seconds))
    per_try = (IPC_ACTIVATE_ATTEMPT_TIMEOUT if attempt_timeout is None
               else max(0.01, attempt_timeout))
    interval = (IPC_ACTIVATE_RETRY_INTERVAL if retry_interval is None
                else max(0.01, retry_interval))
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    deadline = clock() + grace
    while True:
        remaining = deadline - clock()
        if remaining > 0:
            timeout = max(0.01, min(per_try, remaining))
        else:
            timeout = min(per_try, 0.05)
        try:
            delivered, _detail = send_command("activate", timeout=timeout)
        except Exception:
            delivered = False
        if delivered:
            return True
        remaining = deadline - clock()
        if remaining <= 0:
            return False
        sleep(min(interval, remaining))


def _report_ipc_startup_failure() -> None:
    print(
        "crescent: another Crescent instance is running but did not respond "
        "to activation",
        file=sys.stderr,
    )


def _start_ipc_for_gui(controller, app) -> tuple[object | None, bool | int]:
    """Bind GUI single-instance IPC; return ``(ipc_server, should_exit)``.

    A live peer (including a first instance still inside ``controller.start()``
    and therefore not yet serving its Qt event loop) gets a bounded activation
    retry and ``should_exit=True`` (exit 0) instead of launching a duplicate
    GUI. If activation fails, the socket is re-probed by retrying startup once:
    a dead peer's stale/gone socket is reclaimed and startup continues, while
    a still-live but unresponsive peer returns an explicit nonzero exit status
    rather than silently exiting success. Other startup failures (foreign path,
    permissions) keep the prior fallback.
    """
    from ..ipc import IpcServer, send_command

    def _close_quietly(server) -> None:
        try:
            server.close()
        except Exception:
            pass

    def _attach(server) -> tuple[object, bool]:
        try:
            app._crescent_ipc = server
        except Exception:
            pass
        try:
            app.aboutToQuit.connect(server.close)
        except Exception:
            pass
        return server, False

    ipc_server = IpcServer(controller)
    try:
        started = ipc_server.start()
    except Exception:
        _close_quietly(ipc_server)
        return None, False
    if started:
        return _attach(ipc_server)
    live_peer = bool(getattr(ipc_server, "existing_instance", False))
    _close_quietly(ipc_server)
    if live_peer:
        if _activate_existing_instance():
            return None, True
        # The peer died or never accepted activation during the grace. Retry
        # binding once: a stale/gone socket is reclaimed under the lifecycle
        # lock, whereas a still-live socket reports existing_instance again.
        retry_server = IpcServer(controller)
        try:
            retried = retry_server.start()
        except Exception:
            _close_quietly(retry_server)
            _report_ipc_startup_failure()
            return None, 1
        if retried:
            return _attach(retry_server)
        retry_live = bool(getattr(retry_server, "existing_instance", False))
        _close_quietly(retry_server)
        if retry_live:
            _report_ipc_startup_failure()
            return None, 1
        still_running, _detail = send_command("activate", timeout=0.5)
        return None, bool(still_running)
    still_running, _detail = send_command("activate", timeout=0.5)
    return None, bool(still_running)


def run_app(headless: bool = False, screenshot_path: str | None = None,
            dump: bool = False, page: int | None = None,
            settings_page: int | None = None) -> int:
    gui_mode = not (headless or screenshot_path or dump)
    if gui_mode:
        # Single instance: a second GUI launch raises the running window and
        # exits before creating another QApplication/engine.
        try:
            from ..ipc import send_command
            already_running, _detail = send_command("activate", timeout=0.2)
            if already_running:
                return 0
        except Exception:
            pass
    if not gui_mode:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")
    apply_render_environment(headless=not gui_mode)

    # Structured rotating file logging (task 1.2)
    try:
        setup_logging()
        install_exception_hooks()
    except Exception:
        pass  # best-effort; do not break startup

    from PySide6.QtCore import Qt, QTimer, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
    from PySide6.QtWidgets import QApplication

    try:
        from PySide6.QtQuickControls2 import QQuickStyle
        QQuickStyle.setStyle("Basic")
    except Exception:
        pass

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    os.environ.pop("QT_STYLE_OVERRIDE", None)
    _hush_portal_services_warning()
    # The user desktop entry is pure filesystem I/O; keep it off the startup
    # path so window creation/first paint never waits for it.
    try:
        Thread(target=_ensure_user_desktop_file,
               name="crescent-desktop-entry", daemon=True).start()
    except Exception:
        _ensure_user_desktop_file()

    app = QApplication(sys.argv)
    try:
        if hasattr(app, "setWheelScrollLines"):
            app.setWheelScrollLines(8)
    except Exception:
        pass
    try:
        app.setDesktopFileName(APP_ID)
    except Exception:
        pass
    _install_quit_signals(app)

    from ..i18n import apply_locale, register_engine
    from .controller import AppController
    from .icons import CaptureImageProvider, IconProvider
    from .theme import Colors, load_fonts

    controller = AppController(headless=headless or bool(screenshot_path) or dump)
    try:
        apply_locale(getattr(controller.cfg, "locale", "system"), app=app)
    except Exception:
        pass
    families = load_fonts()
    if families:
        try:
            ui_font = next((f for f in families if f == "Inter"), families[0])
            controller.colors.setFontFamily(ui_font)
        except Exception:
            pass

    # The tray must exist before QML loads so App.trayAvailable is already
    # correct for start-minimized and close-to-tray.
    tray = None
    if gui_mode:
        try:
            from .tray import TrayIcon

            tray = TrayIcon(controller,
                            Path(__file__).parent / "assets" / "crescent.svg")
            app._crescent_tray = tray
            controller.quitRequested.connect(app.quit)
            app.aboutToQuit.connect(tray.hide)
            if tray.available:
                # Closing is handled explicitly in QML; Qt must not quit while
                # the window is hidden in the tray.
                app.setQuitOnLastWindowClosed(False)
        except Exception:
            controller.setTrayAvailable(False)
            tray = None

    qmlRegisterSingletonInstance(AppController, "Crescent", 1, 0, "App", controller)
    qmlRegisterSingletonInstance(Colors, "Crescent", 1, 0, "Colors", controller.colors)

    engine = QQmlApplicationEngine()
    register_engine(engine)
    engine.addImageProvider("icons", IconProvider())
    engine.addImageProvider("capture", CaptureImageProvider(controller))

    warnings: list[str] = []

    def on_warnings(items):
        for item in items:
            warnings.append(str(item.toString()))

    try:
        engine.warnings.connect(on_warnings)
    except Exception:
        pass

    qml_dir = Path(__file__).parent / "qml"
    main_qml = qml_dir / "Main.qml"
    if not main_qml.is_file():
        print(f"crescent: QML entry point missing: {main_qml}", file=sys.stderr)
        controller.shutdown()
        return 1
    engine.load(QUrl.fromLocalFile(str(main_qml)))
    if not engine.rootObjects():
        for w in warnings:
            print(f"crescent: QML: {w}", file=sys.stderr)
        controller.shutdown()
        return 1

    def _show_main_window() -> None:
        try:
            objects = engine.rootObjects()
            if not objects:
                return
            window = objects[0]
            from PySide6.QtGui import QWindow
            if window.visibility() == QWindow.Visibility.Minimized:
                window.showNormal()
            else:
                window.show()
            raiser = getattr(window, "raise_", None) or getattr(window, "raise", None)
            if callable(raiser):
                raiser()
            window.requestActivate()
        except Exception:
            pass

    controller.activateRequested.connect(_show_main_window)

    if page is not None:
        controller.setCurrentPage(page)
    if settings_page is not None:
        controller.setSettingsPage(settings_page)

    if dump:
        try:
            from PySide6.QtQuick import QQuickItem
            root = engine.rootObjects()[0]
            for item in root.findChildren(QQuickItem):
                name = item.objectName()
                if name:
                    print(f"{name}: x={item.x():.0f} y={item.y():.0f} "
                          f"w={item.width():.0f} h={item.height():.0f}")
        except Exception as e:
            print(f"crescent: dump failed: {e}", file=sys.stderr)
        QTimer.singleShot(0, app.quit)
        rc = app.exec()
        controller.shutdown()
        return 0 if rc == 0 else rc

    if screenshot_path:
        captured = False

        def capture():
            nonlocal captured
            try:
                window = engine.rootObjects()[0]
                image = window.grabWindow()
                if image is not None and not image.isNull():
                    captured = image.save(screenshot_path)
                    if captured:
                        print(f"crescent: screenshot saved to {screenshot_path}")
                    else:
                        print(f"crescent: could not save screenshot to {screenshot_path}", file=sys.stderr)
                else:
                    print("crescent: screenshot capture returned an empty image", file=sys.stderr)
            except Exception as e:
                print(f"crescent: screenshot failed: {e}", file=sys.stderr)
            app.quit()

        QTimer.singleShot(900, capture)
        rc = app.exec()
        controller.shutdown()
        for w in warnings:
            print(f"crescent: QML warning: {w}", file=sys.stderr)
        return 0 if rc == 0 and captured and not warnings else 1

    if headless:
        # Let deferred bindings and the first layout/render pass complete.
        QTimer.singleShot(200, app.quit)
        rc = app.exec()
        controller.shutdown()
        for w in warnings:
            print(f"crescent: QML warning: {w}", file=sys.stderr)
        return 0 if rc == 0 and not warnings else 1

    if controller.startMinimized:
        window = engine.rootObjects()[0]
        if controller.trayAvailable:
            window.hide()
        else:
            window.showMinimized()

    ipc_server = None
    if gui_mode:
        try:
            ipc_server, should_exit = _start_ipc_for_gui(controller, app)
        except Exception:
            ipc_server, should_exit = None, False
        if should_exit:
            try:
                controller.shutdown()
            except Exception:
                pass
            if should_exit is True:
                return 0
            if isinstance(should_exit, int):
                return int(should_exit)
            return 1

    controller.start()
    rc = app.exec()
    if ipc_server is not None:
        ipc_server.close()
    controller.shutdown()
    return rc
