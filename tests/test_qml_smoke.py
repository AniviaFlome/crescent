"""Load the real QML tree offscreen and exercise every page and flavor."""
from pathlib import Path

import pytest


def _qml_dir() -> Path:
    from crescent.ui import app as app_module

    return Path(app_module.__file__).parent / "qml"


def test_main_qml_loads_and_switches(qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtQml")
    from PySide6.QtCore import QMetaObject, QObject, QPointF, Qt, QUrl, qInstallMessageHandler
    from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression, qmlRegisterSingletonInstance
    from PySide6.QtQuick import QQuickItem, QQuickWindow
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtTest import QTest

    from crescent.ui.controller import AppController
    from crescent.ui.icons import CaptureImageProvider, IconProvider
    from crescent.ui.theme import Colors

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    main_qml = _qml_dir() / "Main.qml"
    assert main_qml.is_file(), f"QML entry point missing: {main_qml}"

    QQuickStyle.setStyle("Basic")

    controller = AppController(headless=True)
    controller.processRequested.disconnect()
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

        window = engine.rootObjects()[0]
        assert isinstance(window, QQuickWindow)

        def item(name):
            # Repeater delegates belong to the visual tree, not necessarily
            # the window's QObject ownership tree.
            pending = [window.contentItem()]
            while pending:
                candidate = pending.pop()
                if candidate.objectName() == name:
                    return candidate
                pending.extend(candidate.childItems())
            found = window.findChild(QQuickItem, name)
            assert found is not None, name
            return found

        def click_item(name):
            target = item(name)
            point = target.mapToScene(QPointF(target.width() / 2, target.height() / 2))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=point.toPoint())
            qapp.processEvents()

        # Exercise actual layouts at the supported minimum and default sizes,
        # not just a tree that loaded successfully without ever rendering.
        for width, height in ((960, 640), (1180, 780), (1440, 900)):
            window.resize(width, height)
            for page in range(5):
                controller.setCurrentPage(page)
                QTest.qWait(20)
            for settings_page in range(8):
                controller.setCurrentPage(3)
                controller.setSettingsPage(settings_page)
                QTest.qWait(20)
            controller.setCurrentPage(0)
            QTest.qWait(20)
            for name in ("captureOnceButton", "startCaptureButton", "pickRegionButton"):
                control = item(name)
                position = control.mapToScene(QPointF(0, 0))
                assert control.isVisible()
                assert 0 <= position.x() < width
                assert 0 <= position.y() < height
                assert position.x() + control.width() <= width
                assert position.y() + control.height() <= height
            for bar in window.findChildren(QQuickItem, "appScrollBar"):
                if bar.isVisible() and not bar.property("horizontal"):
                    parent = bar.parentItem()
                    assert abs(bar.x() + bar.width() - parent.width()) < 1
                    assert abs(bar.height() - parent.height()) < 1

        # Dense-console geometry contracts: one gutter system, equal panel
        # rows, aligned columns and shared control heights. The first
        # redesign pass shipped ragged metric cards and drifting columns;
        # these assertions keep the alignment language from regressing.
        def live_children():
            def in_live(target):
                p = target
                while p is not None:
                    if p.objectName() == "livePage":
                        return True
                    p = p.parentItem()
                return False
            pending, out = [window.contentItem()], []
            while pending:
                candidate = pending.pop()
                if in_live(candidate):
                    out.append(candidate)
                pending.extend(candidate.childItems())
            return out

        def by_class(prefix):
            return [i for i in live_children()
                    if str(i.metaObject().className()).startswith(prefix)]

        for prefix in ("MetricPanel", "SignalChainCard"):
            row = by_class(prefix)
            assert len(row) == 4, prefix
            assert all(abs(i.height() - row[0].height()) <= 1 for i in row), prefix
            assert all(abs(i.mapToScene(QPointF(0, 0)).y()
                           - row[0].mapToScene(QPointF(0, 0)).y()) <= 1 for i in row), prefix

        labels = by_class("SectionLabel")
        assert len(labels) == 4
        assert all(abs(i.height() - labels[0].height()) <= 1 for i in labels)

        bar_controls = [item(n) for n in
                        ("captureOnceButton", "startCaptureButton",
                         "pickRegionButton", "moreActionsButton")]
        assert len({round(c.height()) for c in bar_controls}) == 1
        assert all(abs(c.mapToScene(QPointF(0, 0)).y()
                       - bar_controls[0].mapToScene(QPointF(0, 0)).y()) <= 1
                   for c in bar_controls)

        assert abs(item("previewCard").mapToScene(QPointF(0, 0)).y()
                   - item("translationCard").mapToScene(QPointF(0, 0)).y()) <= 1
        left_x = item("liveLeft").mapToScene(QPointF(0, 0)).x()
        right_edge = (item("liveRight").mapToScene(QPointF(0, 0)).x()
                      + item("liveRight").width())
        assert abs(left_x - 16) <= 1, left_x
        assert right_edge <= width - 16 + 1, right_edge

        # Click through the real navigation and primary action wiring.
        for page in range(5):
            click_item(f"navigationPage{page}")
            assert controller.currentPage == page
        controller.setCurrentPage(0)
        QTest.qWait(20)
        requests = []
        controller.processRequested.connect(lambda *args: requests.append(args))
        click_item("captureOnceButton")
        assert len(requests) == 1
        assert controller.busy
        assert not item("captureOnceButton").isEnabled()

        # Every flavor and a few accents must re-evaluate bindings cleanly.
        for flavor in ("mocha", "macchiato", "frappe", "latte", "system"):
            controller.setTheme(flavor)
            qapp.processEvents()
        for accent in ("mauve", "teal", "peach", "lavender"):
            controller.setAccent(accent)
            qapp.processEvents()

        # A translation result drives the Live page bindings.
        from crescent.pipeline import PipelineResult

        controller._on_result(controller._request_id, PipelineResult(
            src="異議あり!", dst="Objection!", provider="google",
            ocr_engine="rapid", confidence=0.93, boxes=[(1, 2, 30, 12)],
            capture_backend="portal", timings={"total": 40},
            capture_width=640, capture_height=120))
        QTest.qWait(20)
        assert item("liveSourceText").property("text") == "異議あり!"
        translation = item("liveTranslationText")
        assert translation.property("text") == "Objection!"
        assert translation.property("readOnly")
        assert translation.property("selectByMouse")
        assert item("captureOnceButton").isEnabled()

        # Long text stays selectable and expands instead of being elided.
        long_text = "A long line of dialogue that must remain readable. " * 100
        controller._present_text("<b>literal source</b>", long_text, "test")
        QTest.qWait(150)
        assert translation.property("text") == long_text
        assert translation.height() >= translation.property("contentHeight")
        source = item("liveSourceText")
        expression = QQmlExpression(engine.rootContext(), source, "Number(textFormat)")
        value, undefined = expression.evaluate()
        assert not undefined and value == 0  # PlainText

        # OCR boxes reach the capture preview and follow the toggle.
        import io as _io
        from PIL import Image as _PILImage
        _buf = _io.BytesIO()
        _PILImage.new("RGB", (200, 100), (10, 20, 30)).save(_buf, format="PNG")
        controller.settings.setValue("show_ocr_boxes", True)
        controller._on_result(controller._request_id, PipelineResult(
            src="s", dst="d", provider="google", ocr_engine="rapid",
            confidence=0.9, boxes=[(10, 20, 40, 15)],
            capture_backend="grim", capture_width=200, capture_height=100,
            timings={"total": 5}, png=_buf.getvalue()))
        controller.setCurrentPage(0)
        QTest.qWait(50)
        layers = window.findChildren(QQuickItem, "ocrBoxLayer")
        assert layers, "no ocrBoxLayer instances"

        def on_live_page(layer):
            p = layer
            while p is not None:
                if p.objectName() == "livePage":
                    return True
                p = p.parent()
            return False

        live_layers = [l for l in layers if on_live_page(l)]
        assert live_layers, "no ocrBoxLayer on the Live page"
        for layer in live_layers:
            assert layer.property("visible") is True
            kids = [c for c in layer.childItems()
                    if c.metaObject().className() != "QQuickRepeater"]
            assert len(kids) == 1
        controller.settings.setValue("show_ocr_boxes", False)
        QTest.qWait(20)
        for layer in live_layers:
            assert layer.property("visible") is False
        controller.settings.setValue("show_ocr_boxes", True)

        # Newly created profiles must be available without restarting the palette.
        controller.createProfile("New game")
        palette = window.findChild(QObject, "commandPalette")
        assert palette is not None
        assert QMetaObject.invokeMethod(palette, "open")
        QTest.qWait(20)
        item("commandSearch").setProperty("text", "Switch profile: New game")
        QTest.qWait(20)
        assert item("commandResults").property("count") == 1
        assert QMetaObject.invokeMethod(palette, "close")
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
