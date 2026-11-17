"""QML application bootstrap."""
from __future__ import annotations

import os
import sys
from pathlib import Path

_DESKTOP_ENTRY = """\
[Desktop Entry]
Type=Application
Name=Crescent
Comment=Linux LunaTranslator alternative (OCR-first)
Exec=crescent
Icon=crescent
Categories=Utility;
StartupWMClass=crescent
"""


def _ensure_user_desktop_file() -> None:
    """Install ~/.local/share/applications/crescent.desktop if missing.

    The xdg-desktop-portal daemon resolves the Qt services app-id on the
    *host* side, so the nix store's share/applications/crescent.desktop is
    invisible to it ("App info not found for 'crescent'"). A user-level
    desktop file lets the portal (and launchers) resolve the id.
    Best-effort: never break startup over this.
    """
    try:
        target = Path.home() / ".local" / "share" / "applications" / "crescent.desktop"
        try:
            if target.is_file() and target.read_text(encoding="utf-8") == _DESKTOP_ENTRY:
                return
        except OSError:
            pass
        target.parent.mkdir(parents=True, exist_ok=True)
        # Don't clobber a foreign entry: only write when missing or when it
        # already looks like ours (same Exec/StartupWMClass).
        try:
            if target.is_file():
                existing = target.read_text(encoding="utf-8", errors="replace")
                if "StartupWMClass=crescent" not in existing and "Exec=crescent" not in existing:
                    return
        except OSError:
            pass
        try:
            target.write_text(_DESKTOP_ENTRY, encoding="utf-8")
        except OSError:
            pass
    except Exception:
        pass


def _hush_portal_services_warning() -> None:
    """Hide the harmless 'Failed to register with host portal' warning.

    Qt's platform-services integration calls RegisterClient on startup;
    without a Flatpak-style app-id the portal answers "App info not found"
    and Qt logs at warning level. Crescent's own portal D-Bus calls
    (ScreenCast/Screenshot/GlobalShortcuts) are unaffected, so filter just
    this category instead of showing a scary line on every launch.
    """
    try:
        from PySide6.QtCore import QLoggingCategory
        QLoggingCategory.setFilterRules("qt.qpa.services.warning=false")
    except Exception:
        pass
    try:
        prev = os.environ.get("QT_LOGGING_RULES", "")
        rule = "qt.qpa.services.warning=false"
        if rule not in prev:
            os.environ["QT_LOGGING_RULES"] = (prev + ";" + rule).strip(";")
    except Exception:
        pass


def run_app(headless: bool = False, screenshot_path: str | None = None,
            dump: bool = False, page: int | None = None,
            settings_page: int | None = None) -> int:
    if headless or screenshot_path or dump:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
        os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")

    from PySide6.QtCore import QTimer, QUrl, Qt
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

    _hush_portal_services_warning()
    _ensure_user_desktop_file()

    app = QApplication(sys.argv)
    try:
        app.setDesktopFileName("crescent")
    except Exception:
        pass

    from .controller import AppController
    from .icons import CaptureImageProvider, IconProvider
    from .theme import Colors, load_fonts

    controller = AppController(headless=headless or bool(screenshot_path) or dump)
    families = load_fonts()
    if families:
        try:
            controller.colors.setFontFamily(families[0])
        except Exception:
            pass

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

    controller.start()
    rc = app.exec()
    controller.shutdown()
    return rc
