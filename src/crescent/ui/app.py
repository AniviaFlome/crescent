"""QML application bootstrap."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from .. import APP_ID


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


def _desktop_entry_text() -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Crescent\n"
        "Comment=Linux LunaTranslator alternative (OCR-first)\n"
        f"Exec={_desktop_exec()}\n"
        "Icon=crescent\n"
        "Categories=Utility;\n"
        f"StartupWMClass={APP_ID}\n"
    )


def _ensure_user_desktop_file() -> None:
    """Install ~/.local/share/applications/<APP_ID>.desktop if missing.

    The xdg-desktop-portal daemon resolves the host app-id on the *host* side
    (requiring a valid reverse-DNS desktop entry id on xdg-desktop-portal >=
    1.20), so the nix store's share/applications desktop entry is invisible to
    it. A user-level desktop file lets the portal (and launchers) resolve the
    id. Best-effort: never break startup over this.
    """
    try:
        entry = _desktop_entry_text()
        target = Path.home() / ".local" / "share" / "applications" / f"{APP_ID}.desktop"
        try:
            if target.is_file() and target.read_text(encoding="utf-8") == entry:
                return
        except OSError:
            pass
        target.parent.mkdir(parents=True, exist_ok=True)
        # Don't clobber a foreign entry: only write when missing or when it
        # already looks like ours (same Exec/StartupWMClass).
        try:
            if target.is_file():
                existing = target.read_text(encoding="utf-8", errors="replace")
                if f"StartupWMClass={APP_ID}" not in existing and "crescent" not in existing.lower():
                    return
        except OSError:
            pass
        try:
            target.write_text(entry, encoding="utf-8")
        except OSError:
            pass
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


def run_app(headless: bool = False, screenshot_path: str | None = None,
            dump: bool = False, page: int | None = None,
            settings_page: int | None = None) -> int:
    gui_mode = not (headless or screenshot_path or dump)
    if not gui_mode:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")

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

    from .controller import AppController
    from .icons import CaptureImageProvider, IconProvider
    from .theme import Colors, load_fonts

    controller = AppController(headless=headless or bool(screenshot_path) or dump)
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
            from ..ipc import IpcServer
            ipc_server = IpcServer(controller)
            if ipc_server.start():
                app._crescent_ipc = ipc_server
                app.aboutToQuit.connect(ipc_server.close)
            else:
                ipc_server = None
        except Exception:
            ipc_server = None

    controller.start()
    rc = app.exec()
    if ipc_server is not None:
        ipc_server.close()
    controller.shutdown()
    return rc
