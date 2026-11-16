"""Load the real QML tree offscreen and exercise every page and flavor."""
from pathlib import Path

import pytest


def _qml_dir() -> Path:
    from crescent.ui import app as app_module

    return Path(app_module.__file__).parent / "qml"


def test_main_qml_loads_and_switches(qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtQml")
    from PySide6.QtCore import QUrl, qInstallMessageHandler
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
    from PySide6.QtQuickControls2 import QQuickStyle

    from crescent.ui.controller import AppController
    from crescent.ui.icons import CaptureImageProvider, IconProvider
    from crescent.ui.theme import Colors

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    main_qml = _qml_dir() / "Main.qml"
    assert main_qml.is_file(), f"QML entry point missing: {main_qml}"

    QQuickStyle.setStyle("Basic")

    controller = AppController(headless=True)
    qmlRegisterSingletonInstance(AppController, "Crescent", 1, 0, "App", controller)
    qmlRegisterSingletonInstance(Colors, "Crescent", 1, 0, "Colors", controller.colors)

    engine = QQmlApplicationEngine()
    engine.addImageProvider("icons", IconProvider())
    engine.addImageProvider("capture", CaptureImageProvider(controller))

    warnings: list[str] = []
    engine.warnings.connect(
        lambda items: warnings.extend(str(item.toString()) for item in items))

    messages: list[tuple[str, str]] = []

    def handler(mode, context, message):
        messages.append((getattr(context, "file", "") or "", message))

    previous_handler = qInstallMessageHandler(handler)
    try:
        engine.load(QUrl.fromLocalFile(str(main_qml)))
        assert engine.rootObjects(), f"Main.qml failed to load: {warnings}"

        # Every page must instantiate without QML errors.
        for page in range(5):
            controller.setCurrentPage(page)
            qapp.processEvents()
        for settings_page in range(8):
            controller.setCurrentPage(3)
            controller.setSettingsPage(settings_page)
            qapp.processEvents()

        # Every flavor and a few accents must re-evaluate bindings cleanly.
        for flavor in ("mocha", "macchiato", "frappe", "latte", "system"):
            controller.setTheme(flavor)
            qapp.processEvents()
        for accent in ("mauve", "teal", "peach", "lavender"):
            controller.setAccent(accent)
            qapp.processEvents()

        # A translation result drives the Live page bindings.
        from crescent.pipeline import PipelineResult

        controller.ocrOnce()
        controller._on_result(controller._request_id, PipelineResult(
            src="異議あり!", dst="Objection!", provider="google",
            ocr_engine="rapid", confidence=0.93, boxes=[(1, 2, 30, 12)],
            capture_backend="portal", timings={"total": 40},
            capture_width=640, capture_height=120))
        qapp.processEvents()
    finally:
        qInstallMessageHandler(previous_handler)
        controller.shutdown()
        engine.deleteLater()

    qml_errors = [
        f"{path}: {message}" for path, message in messages
        if path.endswith(".qml") and "error" in message.lower()
    ]
    assert not qml_errors, "QML runtime errors:\n" + "\n".join(qml_errors)
    assert not warnings, "QML warnings:\n" + "\n".join(warnings)
