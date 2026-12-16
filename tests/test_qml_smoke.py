"""Load the real QML tree offscreen and exercise every page and flavor."""
import os
from pathlib import Path

import pytest


def _qml_dir() -> Path:
    from crescent.ui import app as app_module

    return Path(app_module.__file__).parent / "qml"


def test_main_qml_loads_and_switches(qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtQml")
    from PySide6.QtCore import (
        QMetaObject,
        QObject,
        QPointF,
        Qt,
        QUrl,
        qInstallMessageHandler,
    )
    from PySide6.QtQml import (
        QQmlApplicationEngine,
        QQmlExpression,
        qmlRegisterSingletonInstance,
    )
    from PySide6.QtQuick import QQuickItem, QQuickWindow
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtTest import QTest

    from crescent.ui.controller import AppController
    from crescent.ui.icons import CaptureImageProvider, IconProvider
    from crescent.ui.theme import Colors, load_fonts

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    main_qml = _qml_dir() / "Main.qml"
    assert main_qml.is_file(), f"QML entry point missing: {main_qml}"

    QQuickStyle.setStyle("Basic")

    # The shipped look registers the bundled families; do the same so the
    # geometry contracts and golden images measure the real typography.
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

        # The guided setup wizard is the primary first-run experience. It
        # starts visible on a fresh profile, navigates with saved state, and
        # dismisses cleanly before the page layout/golden contracts run.
        wizard = item("onboardingWizard")
        assert wizard.isVisible()
        assert controller.onboardingVisible
        assert controller.onboardingStep == 0
        step_label = item("onboardingStepLabel")
        assert "Step 1 of 5" in str(step_label.property("text"))
        click_item("onboardingNextButton")
        assert controller.onboardingStep == 1
        assert "Step 2 of 5" in str(step_label.property("text"))
        click_item("onboardingBackButton")
        assert controller.onboardingStep == 0
        click_item("onboardingSkipButton")
        assert not controller.onboardingVisible
        assert not item("onboardingWizard").isVisible()
        QTest.qWait(20)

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

            # Settings nav: ItemDelegate's default 12px vertical padding left
            # only 8px for a 14px icon/label, pushing both 3px below centre.
            navs = []
            pending = [window.contentItem()]
            while pending:
                candidate = pending.pop()
                if str(candidate.metaObject().className()).startswith("NavItem"):
                    navs.append(candidate)
                pending.extend(candidate.childItems())
            assert len(navs) == 8
            for nav in navs:
                nav_icon = nav_label = None
                for child in nav.property("contentItem").childItems():
                    child_class = str(child.metaObject().className())
                    if child_class.startswith("IconImage"):
                        nav_icon = child
                    elif child_class.startswith("QQuickText"):
                        nav_label = child
                assert nav_icon is not None and nav_label is not None
                nav_center = nav.mapToScene(QPointF(0, nav.height() / 2)).y()
                for child in (nav_icon, nav_label):
                    child_center = child.mapToScene(
                        QPointF(0, child.height() / 2)).y()
                    assert abs(child_center - nav_center) <= 1, (
                        nav.property("label"), child_center, nav_center)

            controller.setCurrentPage(0)
            QTest.qWait(20)
            for name in ("regionStaleBanner",):
                banner = item(name)
                assert banner is not None, name
                assert not banner.isVisible(), name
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
        def wait_settled(targets, tries=120):
            # Poll until every target's scene position stops moving: real
            # fonts make the first console layout slower than a fixed
            # qWait, and asserting mid-polish is nondeterministic. All
            # compared items must be quiet — settling one side of a
            # comparison races the other.
            targets = list(targets)
            last = [t.mapToScene(QPointF(0, 0)).y() for t in targets]
            stable = [0] * len(targets)
            for _ in range(tries):
                qapp.processEvents()
                QTest.qWait(10)
                quiet = True
                for i, t in enumerate(targets):
                    y = t.mapToScene(QPointF(0, 0)).y()
                    if abs(y - last[i]) < 0.5:
                        stable[i] += 1
                        if stable[i] < 3:
                            quiet = False
                    else:
                        stable[i] = 0
                        quiet = False
                    last[i] = y
                if quiet:
                    return True
            return False

        assert wait_settled([item("metricStrip"), item("translationCard")]), \
            "console layout never settled"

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

        # Minimalist console geometry contracts: aligned session bar controls,
        # non-overlapping primary and companion columns within the 16px gutter.
        bar_controls = [item(n) for n in
                        ("captureOnceButton", "startCaptureButton",
                         "pickRegionButton", "moreActionsButton")]
        assert len({round(c.height()) for c in bar_controls}) == 1
        assert all(abs(c.mapToScene(QPointF(0, 0)).y()
                       - bar_controls[0].mapToScene(QPointF(0, 0)).y()) <= 1
                   for c in bar_controls)

        left_item = item("liveLeft")
        right_item = item("liveRight")
        left_x = left_item.mapToScene(QPointF(0, 0)).x()
        left_right_edge = left_x + left_item.width()
        right_x = right_item.mapToScene(QPointF(0, 0)).x()
        right_edge = right_x + right_item.width()
        assert abs(left_x - 16) <= 1, left_x
        assert left_right_edge <= right_x + 1, (left_right_edge, right_x)
        assert right_edge <= width - 16 + 1, right_edge

        # Golden images: blurred, downscaled page renders vs committed PNGs.
        # Both sides are normalized to a fixed target size first — the
        # offscreen grab's physical size varies with the session's scale
        # factor. Font AA and hinting noise (including the small Qt 6.10 vs
        # 6.12 stable/dev delta) never trips the blurred diff; a real token,
        # layout or color regression does. Re-bake deliberately:
        #   CRESCENT_UPDATE_GOLDENS=1 ... -m pytest tests/test_qml_smoke.py
        from PIL import Image, ImageChops, ImageFilter

        window.resize(1180, 780)
        QTest.qWait(40)
        assert (round(window.width()), round(window.height())) == (1180, 780)
        # Coarse fixed grid: session scale factors change the grab's physical
        # size and resampling phase; at ~10px cells that noise averages out
        # while a real token/layout/color regression stays loud.
        golden_target = (118, 78)

        def normalized(path):
            with Image.open(path) as pil:
                return (pil.convert("RGB")
                        .resize(golden_target, Image.LANCZOS)
                        .filter(ImageFilter.GaussianBlur(1.0)))

        golden_failures = []
        update_goldens = bool(os.environ.get("CRESCENT_UPDATE_GOLDENS"))
        golden_dir = Path(__file__).parent / "golden"
        for golden_page in range(5):
            controller.setCurrentPage(golden_page)
            for _ in range(10):
                qapp.processEvents()
                QTest.qWait(50)
            image = window.grabWindow()
            assert image is not None and not image.isNull(), golden_page
            shot_path = tmp_path / f"golden_page{golden_page}.png"
            assert image.save(str(shot_path)), golden_page

            golden_path = golden_dir / f"page{golden_page}.png"
            if update_goldens or not golden_path.exists():
                golden_dir.mkdir(exist_ok=True)
                with Image.open(shot_path) as pil:
                    (pil.convert("RGB")
                     .resize(golden_target, Image.LANCZOS)
                     .save(golden_path))
                continue
            current = normalized(shot_path)
            golden = normalized(golden_path)
            diff = ImageChops.difference(current, golden).convert("L")
            hist = diff.histogram()
            total = diff.width * diff.height
            mean = sum(i * count for i, count in enumerate(hist)) / total
            changed = sum(hist[21:]) / total
            if mean > 4.0 or changed > 0.04:
                golden_failures.append(
                    f"page {golden_page}: mean={mean:.2f}, changed={changed * 100:.1f}%")
        assert not golden_failures, (
            "Golden image regression — restyle intended? Re-bake with "
            "CRESCENT_UPDATE_GOLDENS=1. Otherwise:\n" + "\n".join(golden_failures))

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
        # No disabled/label flicker while a poll is in flight: ocrOnce()
        # queues via _pending_once instead of locking the button.
        assert item("captureOnceButton").isEnabled()

        # Every flavor and a few accents must re-evaluate bindings cleanly.
        for flavor in ("mocha", "macchiato", "frappe", "latte", "system"):
            controller.setTheme(flavor)
            qapp.processEvents()
        for accent in ("mauve", "teal", "peach", "lavender"):
            controller.setAccent(accent)
            qapp.processEvents()

        # Overlay Settings Preview: tight fit around short text, no provider
        # tag by default, and live toggle preview even while paused.
        controller.setCurrentPage(3)
        controller.setSettingsPage(4)
        QTest.qWait(40)
        preview_plate = item("overlayPreviewPlate")
        preview_dst = item("overlayPreviewDst")
        assert preview_dst.property("text") == "Objection!"
        short_w = preview_plate.width()
        assert 40 < short_w < 240, f"Preview plate too wide for 'Objection!': {short_w}"

        controller.settings.setValue("overlay_show_provider", True)
        QTest.qWait(30)
        assert preview_dst.property("text") == "[google] Objection!"
        assert preview_plate.width() > short_w

        controller.settings.setValue("overlay_show_provider", False)
        QTest.qWait(30)
        assert preview_dst.property("text") == "Objection!"

        short_h = preview_plate.height()
        controller._last_dst = (
            "A much longer preview translation that should wrap inside the "
            "maximum preview width without leaving blank trailing space."
        )
        controller.stateChanged.emit()
        QTest.qWait(30)
        assert preview_plate.width() <= 440
        assert preview_plate.height() > short_h
        controller._last_dst = ""
        controller.stateChanged.emit()
        controller.setCurrentPage(0)
        QTest.qWait(20)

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

        # OCR boxes reach the remaining (Profiles) capture preview and follow
        # the toggle. The Live page no longer shows captured screenshots.
        import io as _io

        from PIL import Image as _PILImage
        _buf = _io.BytesIO()
        _PILImage.new("RGB", (200, 100), (10, 20, 30)).save(_buf, format="PNG")
        controller.settings.setValue("show_ocr_boxes", True)
        controller.setCurrentPage(1)  # Profiles: the still region preview
        controller._on_result(controller._request_id, PipelineResult(
            src="s", dst="d", provider="google", ocr_engine="rapid",
            confidence=0.9, boxes=[(10, 20, 40, 15)],
            capture_backend="grim", capture_width=200, capture_height=100,
            timings={"total": 5}, png=_buf.getvalue()))
        QTest.qWait(50)
        layers = window.findChildren(QQuickItem, "ocrBoxLayer")
        assert layers, "no ocrBoxLayer instances"
        for layer in layers:
            assert layer.property("visible") is True
            kids = [c for c in layer.childItems()
                    if c.metaObject().className() != "QQuickRepeater"]
            assert len(kids) == 1
        controller.settings.setValue("show_ocr_boxes", False)
        QTest.qWait(20)
        for layer in layers:
            assert layer.property("visible") is False
        controller.settings.setValue("show_ocr_boxes", True)
        controller.setCurrentPage(0)

        # Newly created profiles must be available without restarting the palette,
        # and keyboard navigation + highlighting + execution must work cleanly.
        controller.createProfile("New game")
        palette = window.findChild(QObject, "commandPalette")
        assert palette is not None
        assert QMetaObject.invokeMethod(palette, "open")
        QTest.qWait(30)
        results_view = item("commandResults")
        search_field = item("commandSearch")
        total_cmds = results_view.property("count")
        assert total_cmds > 5
        assert results_view.property("currentIndex") == 0
        QTest.keyClick(window, Qt.Key.Key_Down)
        QTest.qWait(20)
        assert results_view.property("currentIndex") == 1
        QTest.keyClick(window, Qt.Key.Key_Up)
        QTest.keyClick(window, Qt.Key.Key_Up)
        QTest.qWait(20)
        assert results_view.property("currentIndex") == total_cmds - 1

        search_field.setProperty("text", "Switch profile: New game")
        QTest.qWait(20)
        assert results_view.property("count") == 1
        assert results_view.property("currentIndex") == 0
        assert QMetaObject.invokeMethod(palette, "close")

        # Keyboard execution via Return runs the selected action and closes.
        assert QMetaObject.invokeMethod(palette, "open")
        QTest.qWait(30)
        search_field.setProperty("text", "Go to Settings")
        QTest.qWait(20)
        assert results_view.property("count") >= 1
        QTest.keyClick(window, Qt.Key.Key_Return)
        QTest.qWait(30)
        assert controller.currentPage == 3
        assert not palette.property("visible")
        controller.setCurrentPage(0)
        QTest.qWait(20)

        # Quick translate panel: hidden by default and opened by the command
        # palette action, with its input, progress, and drop targets intact.
        assert not item("quickTranslatePanel").isVisible()
        assert QMetaObject.invokeMethod(palette, "open")
        QTest.qWait(30)
        search_field.setProperty("text", "Quick translate")
        QTest.qWait(20)
        assert results_view.property("count") >= 1
        QTest.keyClick(window, Qt.Key.Key_Return)
        QTest.qWait(40)
        assert controller.quickTranslateVisible
        assert item("quickTranslatePanel").isVisible()
        assert item("quickTranslateInput") is not None
        assert item("quickTranslateSubmitButton").isEnabled()
        assert item("quickTranslateProgressBar") is not None
        assert item("quickTranslateDropArea") is not None
        controller.closeQuickTranslate()
        QTest.qWait(30)
        assert not item("quickTranslatePanel").isVisible()
        controller.setCurrentPage(0)
        QTest.qWait(20)

        # Task 3.2 surfaces: applied chain on Console/Diagnostics, draft
        # provider-instance editor and multi-key rows in Translation settings.
        controller.setCurrentPage(0)
        QTest.qWait(20)
        assert item("activeChainCard").isVisible()
        controller.setCurrentPage(4)
        QTest.qWait(20)
        assert item("diagnosticsActiveChainCard") is not None
        controller.setCurrentPage(3)
        controller.setSettingsPage(3)
        QTest.qWait(30)
        assert item("addProviderButton") is not None
        assert item("clearCacheButton") is not None
        assert item("providerInstanceCard") is not None
        assert item("pluginManagerCard") is not None
        assert item("refreshPluginsButton") is not None
        assert controller.addProviderInstance("openai-compat", "smoke-llm") == "smoke-llm"
        smoke_idx = controller.providerNames.index("smoke-llm")
        controller.setProviderField(smoke_idx, "endpoint", "https://smoke.example/v1")
        controller.setProviderField(smoke_idx, "model", "smoke-model")
        controller.setProviderKeys(
            smoke_idx, ["secret-smoke-one", "secret-smoke-two"])
        QTest.qWait(40)
        assert item("providerInstanceCard") is not None

        def find_provider_card(row_index):
            pending = [window.contentItem()]
            while pending:
                candidate = pending.pop()
                if (candidate.objectName() == "providerInstanceCard"
                        and candidate.property("rowIndex") == row_index):
                    return candidate
                pending.extend(candidate.childItems())
            return None

        card = find_provider_card(smoke_idx)
        assert card is not None
        key_field = item(f"providerKeyField-{smoke_idx}-0")

        def echo_mode(field):
            expr = QQmlExpression(engine.rootContext(), field, "Number(echoMode)")
            mode, undefined = expr.evaluate()
            assert not undefined
            return int(mode)

        assert echo_mode(key_field) != 0
        card.setProperty("revealKeys", True)
        QTest.qWait(20)
        assert echo_mode(key_field) == 0
        card.setProperty("revealKeys", False)
        QTest.qWait(20)
        assert echo_mode(key_field) != 0
        assert item(f"providerAddKeyButton-{smoke_idx}") is not None
        assert item(f"providerRevealKeysButton-{smoke_idx}") is not None
        assert item(f"providerRemoveKeyButton-{smoke_idx}-0") is not None

        QQmlExpression(engine.rootContext(), card, "addKey()").evaluate()
        QTest.qWait(30)
        assert len(controller._providers.instanceAt(smoke_idx).keys) == 3
        QQmlExpression(engine.rootContext(), card, "removeKeyAt(2)").evaluate()
        QTest.qWait(30)
        assert len(controller._providers.instanceAt(smoke_idx).keys) == 2

        name_field = item(f"providerNameField-{smoke_idx}")
        name_field.setProperty("text", "google")
        QQmlExpression(engine.rootContext(), card, "commitNameField()").evaluate()
        QTest.qWait(20)
        assert name_field.property("text") == "smoke-llm"
        assert card.property("nameError") != ""
        name_field.setProperty("text", "")
        QQmlExpression(engine.rootContext(), card, "commitNameField()").evaluate()
        QTest.qWait(20)
        assert name_field.property("text") == "smoke-llm"
        assert "empty" in str(card.property("nameError")).lower()
        name_field.setProperty("text", "smoke-llm")
        QQmlExpression(engine.rootContext(), card, "commitNameField()").evaluate()
        QTest.qWait(20)
        assert card.property("nameError") == ""

        # Typing through a colliding prefix must not get stuck or rewrite the
        # field while typing; clearing/re-entering stays possible until blur.
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtGui import QKeyEvent

        def type_text(text):
            for ch in text:
                for event_type in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                    event = QKeyEvent(
                        event_type, 0, Qt.KeyboardModifier.NoModifier, ch)
                    QCoreApplication.sendEvent(window, event)
                qapp.processEvents()
                QTest.qWait(10)

        name_field.forceActiveFocus()
        QTest.qWait(20)
        QTest.keyClick(
            window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        type_text("google-2")
        QTest.qWait(40)
        assert name_field.property("text") == "google-2"
        assert controller._providers.instanceAt(smoke_idx).name == "google-2"
        assert card.property("nameError") == ""
        QTest.keyClick(
            window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(window, Qt.Key.Key_Backspace)
        QTest.qWait(30)
        assert name_field.property("text") == ""
        assert "empty" in str(card.property("nameError")).lower()
        assert controller._providers.instanceAt(smoke_idx).name == "google-2"
        type_text("smoke-llm")
        QTest.qWait(40)
        assert name_field.property("text") == "smoke-llm"
        assert controller._providers.instanceAt(smoke_idx).name == "smoke-llm"
        assert card.property("nameError") == ""
        controller.revertSettings()
        QTest.qWait(40)
        assert not controller.settings.dirty

        # Task 5.3: ProfilesPage is composed of focused cards, and its
        # unsaved-changes bar persists across every profile sub-tab.
        controller.setCurrentPage(1)
        QTest.qWait(30)
        for card_name in ("profileBasicsCard", "profileOverlayCard",
                          "profileLearningCard", "profileHookCard"):
            assert item(card_name) is not None, card_name
        assert item("profileBasicsCard").isVisible()
        assert not item("profileOverlayCard").isVisible()
        assert not item("profileLearningCard").isVisible()
        assert not item("profileHookCard").isVisible()
        controller.profileEditor.setValue("dst_lang", "French")
        QTest.qWait(30)
        assert controller.profileEditor.dirty
        for tab_index in range(4):
            click_item(f"profileSubTab{tab_index}")
            QTest.qWait(20)
            assert item("profileUnsavedBar").isVisible()
        assert not item("profileBasicsCard").isVisible()
        assert item("profileHookCard").isVisible()
        assert "Unsaved changes" in str(
            item("profileUnsavedLabel").property("text"))
        for button_name in ("profileResetButton", "profileDiscardButton",
                            "profileSaveButton"):
            assert item(button_name) is not None, button_name
        click_item("profileDiscardButton")
        QTest.qWait(30)
        assert not controller.profileEditor.dirty
        assert not item("profileUnsavedBar").isVisible()
        click_item("profileSubTab0")
        QTest.qWait(20)

        # Task 5.3: the Settings unsaved-changes bar with explicit
        # Discard/Reset/Save actions stays visible on every settings page.
        controller.setCurrentPage(3)
        QTest.qWait(20)
        assert not item("settingsUnsavedBar").isVisible()
        controller.setTheme("latte")
        QTest.qWait(30)
        assert controller.settings.dirty
        assert controller.colors.flavor == "latte"
        for settings_page in range(8):
            controller.setSettingsPage(settings_page)
            QTest.qWait(20)
            assert item("settingsUnsavedBar").isVisible(), settings_page
        label_text = str(item("settingsUnsavedLabel").property("text"))
        assert "Discard" in label_text and "Save settings" in label_text
        for button_name, expected in (
                ("settingsResetButton", "Reset"),
                ("settingsDiscardButton", "Discard"),
                ("settingsSaveButton", "Save settings")):
            button = item(button_name)
            assert button is not None, button_name
            assert expected in str(button.property("text")), button_name
        click_item("settingsDiscardButton")
        QTest.qWait(40)
        assert not controller.settings.dirty
        assert controller.colors.flavor == "graphite"
        assert not item("settingsUnsavedBar").isVisible()
        controller.setCurrentPage(0)
        QTest.qWait(20)

        # Task 5.4: DictionaryPanel source/tokenizer controls, structured rows
        # with furigana/tokens, and offline import/download controls.
        def find_in(root_item, name):
            pending = [root_item]
            while pending:
                candidate = pending.pop()
                if candidate.objectName() == name:
                    return candidate
                pending.extend(candidate.childItems())
            found = root_item.findChild(QQuickItem, name)
            assert found is not None, name
            return found

        def click_qitem(target):
            point = target.mapToScene(QPointF(target.width() / 2,
                                            target.height() / 2))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                             pos=point.toPoint())
            qapp.processEvents()

        def text_values(root_item):
            out = []
            pending = [root_item]
            while pending:
                candidate = pending.pop()
                if str(candidate.metaObject().className()).startswith("QQuickText"):
                    out.append(str(candidate.property("text") or ""))
                pending.extend(candidate.childItems())
            return out

        assert not item("consoleDictionaryPanel").isVisible()
        controller.openDictionaryPanel()
        QTest.qWait(30)
        dict_panel = item("consoleDictionaryPanel")
        assert dict_panel.isVisible()
        assert find_in(dict_panel, "dictSourceCombo") is not None
        assert find_in(dict_panel, "dictTokenizerSwitch") is not None
        assert find_in(dict_panel, "dictDownloadButton") is not None
        assert find_in(dict_panel, "dictImportButton") is not None
        controller.setDictSource("offline")
        QTest.qWait(30)
        source_combo = find_in(dict_panel, "dictSourceCombo")
        assert source_combo.property("displayText") == "Offline only"
        controller.setDictTokenizerEnabled(False)
        QTest.qWait(30)
        assert find_in(dict_panel, "dictTokenizerSwitch").property("checked") is False
        controller.setDictTokenizerEnabled(True)
        QTest.qWait(30)
        assert find_in(dict_panel, "dictTokenizerSwitch").property("checked") is True

        controller._dict_query = "日本"
        controller._dict_lookup_busy = True
        controller._dict_req_id += 1
        controller.stateChanged.emit()
        QTest.qWait(30)
        assert find_in(dict_panel, "dictLookupProgressText").isVisible()
        controller._on_dict_result(
            controller._dict_req_id, "日本",
            [{"word": "日本", "reading": "にほん",
              "meanings": ["Japan"], "parts": ["n"], "source": "jmdict",
              "tokens": [{"surface": "日本", "reading": "にほん"}],
              "furigana": "日本(にほん)"}], "")
        QTest.qWait(30)
        result_texts = text_values(dict_panel)
        assert any("Japan" in t for t in result_texts)
        assert any("日本(にほん)" in t for t in result_texts)
        assert any("日本" in t and "にほん" in t for t in result_texts)
        controller.lookupWord("bad")
        QTest.qWait(20)
        controller._on_dict_result(
            controller._dict_req_id, "bad", [], "network down")
        QTest.qWait(30)
        error_text = find_in(dict_panel, "dictLookupErrorText")
        assert error_text.isVisible()
        assert "network down" in str(error_text.property("text"))
        controller.clearDictResults()
        controller.closeDictionaryPanel()
        controller.setDictSource("auto")
        QTest.qWait(30)
        assert not item("consoleDictionaryPanel").isVisible()

        # Task 5.4: inline Console edit saves a TM override and keeps the
        # pinned read-only liveTranslationText contract.
        controller.cfg.src_lang = "Japanese"
        controller.cfg.dst_lang = "English"
        controller.cfg.auto_detect_lang = False
        controller._present_text(
            "こんにちは", "Hello", "google", "text",
            src_lang="Japanese", dst_lang="English")
        QTest.qWait(40)
        assert item("liveEditTranslationButton").isVisible()
        click_item("liveEditTranslationButton")
        QTest.qWait(30)
        assert item("liveTranslationEdit").isVisible()
        assert item("liveTranslationText").property("readOnly")
        item("liveTranslationEdit").setProperty("text", "Hi!")
        QTest.qWait(20)
        click_item("liveSaveOverrideButton")
        QTest.qWait(40)
        assert controller.lastDst == "Hi!"
        assert controller.lastProvider == "memory"
        assert controller.translation_memory.lookup(
            "Japanese", "English", "こんにちは") == "Hi!"
        live_entry = controller.history_model.entryAt(
            controller.history_model.rowCount() - 1)
        assert live_entry.dst == "Hi!" and live_entry.edited is True
        assert item("liveTranslationText").property("readOnly")
        assert item("liveTranslationText").isVisible()
        assert item("liveTranslationText").property("text") == "Hi!"
        assert not item("liveEditError").isVisible()

        # Empty edit shows visible validation and Cancel restores display.
        click_item("liveEditTranslationButton")
        QTest.qWait(20)
        item("liveTranslationEdit").setProperty("text", "   ")
        QTest.qWait(20)
        click_item("liveSaveOverrideButton")
        QTest.qWait(20)
        assert item("liveEditError").isVisible()
        assert "empty" in str(item("liveEditError").property("text")).lower()
        click_item("liveCancelOverrideButton")
        QTest.qWait(20)
        assert not item("liveTranslationEdit").isVisible()

        # Task 5.4: History detail inline edit + edited marker.
        controller.setCurrentPage(2)
        QTest.qWait(50)
        assert item("historyEditTranslationButton").isVisible()
        click_item("historyEditTranslationButton")
        QTest.qWait(30)
        assert item("historyTranslationEdit").isVisible()
        item("historyTranslationEdit").setProperty("text", "Greetings")
        QTest.qWait(20)
        click_item("historySaveOverrideButton")
        QTest.qWait(50)
        assert controller.translation_memory.lookup(
            "Japanese", "English", "こんにちは") == "Greetings"
        assert controller.lastDst == "Greetings"
        assert item("historyEditedBadge").isVisible()
        history_entry = controller.history_model.entryAt(
            controller.history_model.rowCount() - 1)
        assert history_entry.dst == "Greetings"
        assert history_entry.edited is True

        # Task 5.4: Anki add/test controls surface busy state, errors, and
        # prevent duplicate clicks while in flight.
        anki_sends = []
        anki_tests = []
        controller.ankiSendRequested.disconnect()
        controller.ankiSendRequested.connect(
            lambda rid, payload: anki_sends.append((rid, payload)))
        controller.ankiTestRequested.disconnect()
        controller.ankiTestRequested.connect(
            lambda rid, payload: anki_tests.append((rid, payload)))
        assert item("historyAnkiAddButton").isVisible()
        assert item("historyAnkiTestButton").isVisible()
        assert item("historyAnkiContextSwitch").property("text") == "Context"
        controller.settings.setValue("anki_context_enabled", True)
        controller.settings.setValue("anki_context_content", "sentence")
        QTest.qWait(30)
        click_item("historyAnkiAddButton")
        QTest.qWait(40)
        assert len(anki_sends) == 1
        assert controller.ankiSendBusy
        assert not item("historyAnkiAddButton").isEnabled()
        assert "Sending" in str(
            item("historyAnkiSendStatus").property("text"))
        controller._on_anki_result(
            anki_sends[-1][0], False,
            "AnkiConnect error: duplicate — set Allow")
        QTest.qWait(30)
        assert not controller.ankiSendBusy
        assert "duplicate" in str(
            item("historyAnkiSendStatus").property("text"))
        click_item("historyAnkiTestButton")
        QTest.qWait(40)
        assert len(anki_tests) == 1
        assert controller.ankiTestBusy
        assert not item("historyAnkiTestButton").isEnabled()
        controller._on_anki_test_result(
            anki_tests[-1][0], False, "Anki test failed: connection refused")
        QTest.qWait(30)
        assert not controller.ankiTestBusy
        assert "connection refused" in str(
            item("historyAnkiTestStatus").property("text"))
        controller.revertSettings()
        QTest.qWait(20)

        # Task 5.4: overlay quick controls from Console popup and Hotkeys.
        assert not controller.overlayQuickControlsVisible
        controller.setCurrentPage(0)
        QTest.qWait(20)
        controller.openOverlayQuickControls()
        QTest.qWait(40)
        quick_popup = window.findChild(QObject, "overlayQuickControlsPopup")
        assert quick_popup is not None
        assert quick_popup.property("visible")
        quick_content = quick_popup.property("contentItem")
        old_font = controller.overlayFontPt
        font_inc = find_in(quick_content, "consoleOverlayFontIncreaseButton")
        click_qitem(font_inc)
        QTest.qWait(40)
        assert controller.overlayFontPt == old_font + 1
        assert controller.cfg.overlay_font_pt == old_font + 1
        below_btn = find_in(quick_content, "consoleOverlayAnchorBelow")
        click_qitem(below_btn)
        QTest.qWait(40)
        assert controller.overlayAnchor == "below"
        assert controller.cfg.overlay_anchor == "below"
        down_btn = find_in(quick_content, "consoleOverlayNudgeDown")
        click_qitem(down_btn)
        QTest.qWait(40)
        assert controller.overlayAnchor == "manual"
        assert controller.cfg.overlay_anchor == "manual"
        controller.closeOverlayQuickControls()
        QTest.qWait(30)
        assert not quick_popup.property("visible")

        controller.setCurrentPage(3)
        controller.setSettingsPage(5)
        QTest.qWait(40)
        assert item("hotkeyOverlayQuickControls") is not None
        assert item("hotkeyOverlayFontIncreaseButton") is not None
        assert item("hotkeyOverlayAnchorAbove") is not None
        controller.setCurrentPage(0)
        QTest.qWait(20)

        # Task 5.5: keyboard activation, Escape handling, focus order, focus
        # restoration, and reduced-motion wiring on the real QML tree.
        controller.resetOnboarding()
        QTest.qWait(40)
        assert item("onboardingWizard").isVisible()
        QTest.keyClick(window, Qt.Key.Key_Escape)
        QTest.qWait(40)
        assert not controller.onboardingVisible
        assert not item("onboardingWizard").isVisible()

        controller.setCurrentPage(3)
        controller.setSettingsPage(0)
        QTest.qWait(40)
        reduce_switch = item("reduceMotionSwitch")
        reduce_switch.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(20)
        assert controller.colors.reducedMotion is False
        QTest.keyClick(window, Qt.Key.Key_Return)
        QTest.qWait(30)
        assert controller.settings.values["reduce_motion"] is True
        assert reduce_switch.property("checked") is True
        assert controller.colors.reducedMotion is True
        assert controller.colors.motionDuration(120) == 0
        QTest.keyClick(window, Qt.Key.Key_Space)
        QTest.qWait(30)
        assert controller.settings.values["reduce_motion"] is False
        assert controller.colors.reducedMotion is False
        assert not controller.settings.dirty

        controller.setCurrentPage(0)
        QTest.qWait(20)
        tab_two = item("navigationPage2")
        tab_two.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(20)
        QTest.keyClick(window, Qt.Key.Key_Return)
        QTest.qWait(30)
        assert controller.currentPage == 2
        controller.setCurrentPage(0)
        QTest.qWait(20)
        tab_three = item("navigationPage3")
        tab_three.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(20)
        QTest.keyClick(window, Qt.Key.Key_Space)
        QTest.qWait(30)
        assert controller.currentPage == 3
        controller.setCurrentPage(0)
        QTest.qWait(20)

        start_button = item("startCaptureButton")
        was_running = controller.running
        start_button.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(20)
        QTest.keyClick(window, Qt.Key.Key_Return)
        QTest.qWait(40)
        assert controller.running is not was_running
        if controller.running:
            QTest.keyClick(window, Qt.Key.Key_Return)
            QTest.qWait(40)
            assert controller.running is was_running

        item("liveProfileSelector").forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(20)
        tab_names = []
        for _ in range(20):
            QTest.keyClick(window, Qt.Key.Key_Tab)
            QTest.qWait(15)
            focused = window.activeFocusItem()
            tab_names.append(focused.objectName() if focused is not None else None)
        assert "navigationPage0" in tab_names, tab_names
        assert "captureOnceButton" in tab_names, tab_names
        assert tab_names.index("navigationPage0") < tab_names.index("captureOnceButton")

        capture_button = item("captureOnceButton")
        capture_button.forceActiveFocus(Qt.TabFocusReason)
        QTest.qWait(20)
        controller.openQuickTranslate()
        QTest.qWait(50)
        assert controller.quickTranslateVisible
        assert item("quickTranslatePanel").isVisible()
        QTest.keyClick(window, Qt.Key.Key_Escape)
        QTest.qWait(40)
        assert not controller.quickTranslateVisible
        assert not item("quickTranslatePanel").isVisible()
        assert capture_button.hasActiveFocus()

        palette = window.findChild(QObject, "commandPalette")
        assert palette is not None
        assert QMetaObject.invokeMethod(palette, "open")
        QTest.qWait(40)
        assert palette.property("visible")
        QTest.keyClick(window, Qt.Key.Key_Escape)
        QTest.qWait(40)
        assert not palette.property("visible")
        controller.setCurrentPage(0)
        QTest.qWait(20)

        # Close-to-tray and minimize hide the window when a tray host is
        # reported; the compositor's minimize support is not involved.
        controller.cfg.close_to_tray = True
        controller.setTrayAvailable(True)
        QTest.qWait(30)
        window.close()
        QTest.qWait(50)
        assert not window.isVisible()
        window.show()
        QTest.qWait(30)
        controller.minimizeWindow()
        QTest.qWait(50)
        assert not window.isVisible()
    finally:
        qInstallMessageHandler(previous_handler)
        controller.shutdown()
        engine.deleteLater()
        # Flush deferred deletions: a pending engine teardown corrupts QML
        # type compilation for the next QML test in this process.
        qapp.processEvents()

    qml_errors = [
        f"{path}: {message}" for path, message in messages
        if path.endswith(".qml") and "error" in message.lower()
    ]
    assert not qml_errors, "QML runtime errors:\n" + "\n".join(qml_errors)
    assert not warnings, "QML warnings:\n" + "\n".join(warnings)
