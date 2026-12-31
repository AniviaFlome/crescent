"""Modular Qt Widgets settings category views."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..components.buttons import AppButton
from ..components.controls import (
    ColorSwatchButton,
    HotkeyEdit,
    SecretLineEdit,
    ToggleSwitch,
)
from ..components.layout import Card, SettingRow
from ..floating_reader import DEFAULT_TOOLBAR_ACTIONS, TOOLBAR_ACTION_LABELS


class _BaseSettingsView(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self._rows: list[SettingRow] = []
        self._syncers: list = []
        self._col = QVBoxLayout(self)
        self._col.setContentsMargins(16, 12, 16, 16)
        self._col.setSpacing(12)
        controller.settings.valuesChanged.connect(self._sync_controls)

    def _sync_controls(self) -> None:
        for fn in self._syncers:
            fn()

    def _val(self, key: str, default=None):
        return (self._ctrl.settings.values or {}).get(key, default)

    def _set(self, key: str, value) -> None:
        self._ctrl.settings.setValue(key, value)

    def _reset(self, key: str) -> None:
        self._ctrl.settings.resetValue(key)

    def _add_row(self, card: Card, label: str, control: QWidget, *, key: str = "", desc: str = "", keywords: str = "") -> SettingRow:
        row = SettingRow(
            label,
            control,
            description=desc,
            reset_key=key,
            keywords=keywords,
            on_reset=(lambda _checked=False, k=key: self._reset(k)) if key else None,
            colors=self._ctrl.colors,
        )
        self._rows.append(row)
        card.add_widget(row)
        return row

    def _switch(self, key: str) -> ToggleSwitch:
        sw = ToggleSwitch(bool(self._val(key, False)), colors=self._ctrl.colors)
        sw.toggled.connect(lambda v, k=key: self._set(k, bool(v)))
        self._syncers.append(lambda k=key, w=sw: w.setChecked(bool(self._val(k, False)), emit=False))
        return sw

    def _combo(self, key: str, items: list[tuple[str, str]]) -> QComboBox:
        cb = QComboBox()
        cb.setMinimumWidth(180)
        cur = str(self._val(key, "") or "")
        for value, label in items:
            cb.addItem(label, value)
        idx = cb.findData(cur)
        if idx >= 0:
            cb.setCurrentIndex(idx)
        cb.activated.connect(lambda i, k=key, box=cb: self._set(k, box.itemData(i)))

        def _sync(k=key, box=cb) -> None:
            i = box.findData(str(self._val(k, "") or ""))
            if i >= 0 and box.currentIndex() != i:
                box.blockSignals(True)
                box.setCurrentIndex(i)
                box.blockSignals(False)

        self._syncers.append(_sync)
        return cb

    def _spin(self, key: str, lo: int, hi: int, suffix: str = "") -> QSpinBox:
        sp = QSpinBox()
        sp.setRange(lo, hi)
        if suffix:
            sp.setSuffix(suffix)
        sp.setValue(int(self._val(key, lo) or lo))
        sp.valueChanged.connect(lambda v, k=key: self._set(k, int(v)))

        def _sync(k=key, w=sp, low=lo) -> None:
            val = int(self._val(k, low) or low)
            if w.value() != val:
                w.blockSignals(True)
                w.setValue(val)
                w.blockSignals(False)

        self._syncers.append(_sync)
        return sp

    def _dspin(self, key: str, lo: float, hi: float, step: float = 0.05) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        sp.setValue(float(self._val(key, lo) or lo))
        sp.valueChanged.connect(lambda v, k=key: self._set(k, float(v)))

        def _sync(k=key, w=sp, low=lo) -> None:
            val = float(self._val(k, low) or low)
            if abs(w.value() - val) > 1e-6:
                w.blockSignals(True)
                w.setValue(val)
                w.blockSignals(False)

        self._syncers.append(_sync)
        return sp

    def _text(self, key: str, placeholder: str = "") -> QLineEdit:
        ed = QLineEdit(str(self._val(key, "") or ""))
        ed.setMinimumWidth(220)
        ed.setPlaceholderText(placeholder)
        ed.editingFinished.connect(lambda k=key, e=ed: self._set(k, e.text()))

        def _sync(k=key, e=ed) -> None:
            if not e.hasFocus():
                val = str(self._val(k, "") or "")
                if e.text() != val:
                    e.blockSignals(True)
                    e.setText(val)
                    e.blockSignals(False)

        self._syncers.append(_sync)
        return ed

    def _secret(self, key: str, placeholder: str = "") -> SecretLineEdit:
        ed = SecretLineEdit(str(self._val(key, "") or ""), placeholder=placeholder, colors=self._ctrl.colors)
        ed.setMinimumWidth(240)
        ed.editingFinished.connect(lambda k=key, e=ed: self._set(k, e.text()))

        def _sync(k=key, e=ed) -> None:
            if not e.lineEdit().hasFocus():
                val = str(self._val(k, "") or "")
                if e.text() != val:
                    e.blockSignals(True)
                    e.setText(val)
                    e.blockSignals(False)

        self._syncers.append(_sync)
        return ed

    def matches_filter(self, query: str) -> bool:
        return any(r.matches(query) for r in self._rows)


class GeneralSettingsView(_BaseSettingsView):
    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        c_theme = Card(self.tr("Appearance & Language"))
        flavors = [(f, controller.colors.flavorLabel(f)) for f in controller.colors.availableFlavors]
        theme_cb = self._combo("theme", flavors)
        theme_cb.activated.connect(lambda i: controller.colors.setFlavor(theme_cb.itemData(i)))
        self._add_row(c_theme, self.tr("Theme flavor"), theme_cb, key="theme", desc=self.tr("Graphite default or Catppuccin flavors."))

        accents = [(a, controller.colors.accentLabel(a)) for a in controller.colors.availableAccents]
        accent_cb = self._combo("accent", accents)
        accent_cb.activated.connect(lambda i: controller.colors.setAccent(accent_cb.itemData(i)))
        self._add_row(c_theme, self.tr("Accent color"), accent_cb, key="accent")

        def _sync_theme_colors() -> None:
            fl = str(self._val("theme", "graphite") or "graphite")
            ac = str(self._val("accent", "amber") or "amber")
            if controller.colors.flavor != fl:
                controller.colors.setFlavor(fl)
            if controller.colors.accentName != ac:
                controller.colors.setAccent(ac)

        self._syncers.append(_sync_theme_colors)

        locales = [("system", self.tr("System")), ("en", "English"), ("tr", "Türkçe")]
        self._add_row(c_theme, self.tr("Interface language"), self._combo("locale", locales), key="locale")
        self._add_row(c_theme, self.tr("Reduce motion"), self._switch("reduce_motion"), key="reduce_motion")
        self._col.addWidget(c_theme)

        c_reader = Card(self.tr("Floating Reader (LunaTranslator Mode)"))
        self._add_row(c_reader, self.tr("Start in compact floating reader"), self._switch("ui_start_compact"), key="ui_start_compact")
        self._add_row(c_reader, self.tr("Always on top"), self._switch("reader_always_on_top"), key="reader_always_on_top")
        self._add_row(c_reader, self.tr("Lock toolbar visible"), self._switch("reader_toolbar_locked"), key="reader_toolbar_locked")
        self._add_row(c_reader, self.tr("Transparent background"), self._switch("reader_bg_transparent"), key="reader_bg_transparent")

        op_slider = QSlider(Qt.Orientation.Horizontal)
        op_slider.setRange(0, 100)
        op_slider.setFixedWidth(180)
        op_slider.setValue(round(float(self._val("reader_opacity", 0.88)) * 100))
        op_slider.valueChanged.connect(lambda v: self._set("reader_opacity", v / 100.0))

        def _sync_opacity(sl=op_slider) -> None:
            val = round(float(self._val("reader_opacity", 0.88)) * 100)
            if sl.value() != val:
                sl.blockSignals(True)
                sl.setValue(val)
                sl.blockSignals(False)

        self._syncers.append(_sync_opacity)
        self._add_row(c_reader, self.tr("Background opacity"), op_slider, key="reader_opacity")

        # Customizable toolbar actions
        tb_label = QLabel(self.tr("Toolbar buttons:"))
        tb_label.setProperty("role", "muted")
        c_reader.add_widget(tb_label)
        current_actions = set(self._val("reader_toolbar_actions", DEFAULT_TOOLBAR_ACTIONS) or DEFAULT_TOOLBAR_ACTIONS)
        self._tb_checks: dict[str, QCheckBox] = {}
        grid_row = QHBoxLayout()
        col_a, col_b = QVBoxLayout(), QVBoxLayout()
        for idx, act_id in enumerate(DEFAULT_TOOLBAR_ACTIONS):
            cb = QCheckBox(TOOLBAR_ACTION_LABELS.get(act_id, act_id))
            cb.setChecked(act_id in current_actions)
            cb.toggled.connect(self._sync_toolbar_actions)
            self._tb_checks[act_id] = cb
            (col_a if idx % 2 == 0 else col_b).addWidget(cb)
        grid_row.addLayout(col_a)
        grid_row.addLayout(col_b)
        c_reader.add_layout(grid_row)

        def _sync_tb_checks() -> None:
            active = set(self._val("reader_toolbar_actions", DEFAULT_TOOLBAR_ACTIONS) or DEFAULT_TOOLBAR_ACTIONS)
            for aid, cb in self._tb_checks.items():
                want = aid in active
                if cb.isChecked() != want:
                    cb.blockSignals(True)
                    cb.setChecked(want)
                    cb.blockSignals(False)

        self._syncers.append(_sync_tb_checks)
        self._col.addWidget(c_reader)

        c_beh = Card(self.tr("Behavior"))
        self._add_row(c_beh, self.tr("Start minimized to tray"), self._switch("start_minimized"), key="start_minimized")
        self._add_row(c_beh, self.tr("Close to tray"), self._switch("close_to_tray"), key="close_to_tray")
        self._add_row(c_beh, self.tr("Auto-save history"), self._switch("history_autosave"), key="history_autosave")
        self._add_row(c_beh, self.tr("History limit"), self._spin("history_limit", 10, 10000), key="history_limit")
        self._add_row(c_beh, self.tr("Live source font size"), self._spin("live_src_pt", 9, 32, " px"), key="live_src_pt")
        self._add_row(c_beh, self.tr("Live translation font size"), self._spin("live_translation_pt", 10, 40, " px"), key="live_translation_pt")
        self._add_row(c_beh, self.tr("Show source text"), self._switch("live_show_source"), key="live_show_source")
        self._col.addWidget(c_beh)
        self._col.addStretch(1)

    def _sync_toolbar_actions(self) -> None:
        ordered = [aid for aid in DEFAULT_TOOLBAR_ACTIONS if self._tb_checks[aid].isChecked()]
        self._set("reader_toolbar_actions", ordered)


class CaptureSettingsView(_BaseSettingsView):
    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        c = Card(self.tr("Screen Capture & Triggering"))
        backends = [("auto", "Auto"), ("portal", "Wayland Portal (PipeWire)"), ("grim", "grim"), ("mss", "mss (X11)")]
        self._add_row(c, self.tr("Capture backend"), self._combo("capture_backend", backends), key="capture_backend")
        modes = [("analysis", "Analysis (auto settle)"), ("period", "Periodic interval"), ("trigger", "Manual trigger")]
        self._add_row(c, self.tr("OCR trigger mode"), self._combo("ocr_auto_mode", modes), key="ocr_auto_mode")
        self._add_row(c, self.tr("Interval"), self._spin("interval_ms", 100, 100000, " ms"), key="interval_ms")
        self._add_row(c, self.tr("Fast poll tick"), self._spin("fast_tick_ms", 100, 2000, " ms"), key="fast_tick_ms")
        self._add_row(c, self.tr("Stability threshold"), self._dspin("image_stability_threshold", 0.0, 1.0), key="image_stability_threshold")
        self._add_row(c, self.tr("Consistency threshold"), self._dspin("image_consistency_threshold", 0.0, 1.0), key="image_consistency_threshold")
        self._add_row(c, self.tr("Text edit-distance skip"), self._spin("ocr_text_diff", 0, 100), key="ocr_text_diff")
        self._add_row(c, self.tr("Show OCR boxes in preview"), self._switch("show_ocr_boxes"), key="show_ocr_boxes")
        self._add_row(c, self.tr("Pinned portal only"), self._switch("portal_pinned_only"), key="portal_pinned_only")
        self._col.addWidget(c)
        self._col.addStretch(1)


class OcrSettingsView(_BaseSettingsView):
    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        c = Card(self.tr("OCR Engine"))
        engines = [
            ("auto", "Auto"),
            ("rapid", "RapidOCR (ONNX)"),
            ("manga", "MangaOCR"),
            ("tesseract", "Tesseract"),
            ("ocrspace", "OCR.Space"),
            ("gvision", "Google Vision"),
        ]
        self._add_row(c, self.tr("OCR engine"), self._combo("ocr_engine", engines), key="ocr_engine")
        self._add_row(c, self.tr("Use CUDA GPU"), self._switch("ocr_use_cuda"), key="ocr_use_cuda")
        self._add_row(c, self.tr("Vertical Japanese text"), self._switch("ocr_vertical_text"), key="ocr_vertical_text")
        self._add_row(c, self.tr("Direction classifier"), self._switch("ocr_cls_enabled"), key="ocr_cls_enabled")
        self._add_row(c, self.tr("Filter HUD noise"), self._switch("ocr_filter_hud_noise"), key="ocr_filter_hud_noise")
        colors = [("gray", "Grayscale"), ("color", "Color"), ("bright", "Bright text")]
        self._add_row(c, self.tr("Color preprocessing"), self._combo("ocr_color_mode", colors), key="ocr_color_mode")
        self._add_row(c, self.tr("Max image side"), self._spin("ocr_max_side", 320, 4096, " px"), key="ocr_max_side")
        self._add_row(c, self.tr("OCR.Space API key"), self._secret("ocrspace_api_key"), key="ocrspace_api_key")
        self._add_row(c, self.tr("Google Vision API key"), self._secret("gvision_api_key"), key="gvision_api_key")
        self._col.addWidget(c)
        self._col.addStretch(1)


class TranslationSettingsView(_BaseSettingsView):
    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        from ....translate.openai_compat import PRESETS

        c = Card(self.tr("Translation Providers & Caching"))
        self._add_row(c, self.tr("Use translation cache"), self._switch("use_trans_cache"), key="use_trans_cache")
        self._add_row(c, self.tr("Context lines"), self._spin("context_lines", 0, 50), key="context_lines")
        self._add_row(c, self.tr("Ollama host"), self._text("ollama_host", "http://127.0.0.1:11434"), key="ollama_host")
        self._add_row(c, self.tr("Ollama model"), self._text("ollama_model"), key="ollama_model")

        preset_cb = QComboBox()
        preset_cb.setMinimumWidth(220)
        preset_cb.addItem(self.tr("Select preset…"), "")
        for name, url in PRESETS.items():
            preset_cb.addItem(f"{name} ({url})", url)
        openai_ep_edit = self._text("openai_endpoint", "https://api.openai.com/v1")

        def _apply_preset(idx: int) -> None:
            url = preset_cb.itemData(idx)
            if url:
                openai_ep_edit.setText(str(url))
                self._set("openai_endpoint", str(url))

        preset_cb.activated.connect(_apply_preset)
        self._add_row(c, self.tr("OpenAI-compat preset"), preset_cb, keywords="llama-swap lm-studio koboldcpp vllm tabbyapi local")
        self._add_row(c, self.tr("OpenAI endpoint"), openai_ep_edit, key="openai_endpoint")
        self._add_row(c, self.tr("OpenAI model"), self._text("openai_model"), key="openai_model")
        self._add_row(c, self.tr("OpenAI API key"), self._secret("openai_api_key"), key="openai_api_key")
        self._add_row(c, self.tr("DeepL API key"), self._secret("deepl_api_key"), key="deepl_api_key")
        self._add_row(c, self.tr("LibreTranslate host"), self._text("libre_host"), key="libre_host")
        self._add_row(c, self.tr("Lingva host"), self._text("lingva_host"), key="lingva_host")
        self._col.addWidget(c)

        c_llama = Card(self.tr("Local AI (llama.cpp / llama-swap)"))
        self._add_row(
            c_llama,
            self.tr("Managed llama-server"),
            self._switch("llamacpp_managed"),
            key="llamacpp_managed",
            desc=self.tr("Launch and manage a local llama-server subprocess for a GGUF file."),
            keywords="llama.cpp llamacpp gguf local server",
        )

        gguf_wrap = QWidget()
        gguf_l = QHBoxLayout(gguf_wrap)
        gguf_l.setContentsMargins(0, 0, 0, 0)
        gguf_l.setSpacing(6)
        gguf_edit = self._text("llamacpp_model_path", "/path/to/model.gguf")
        gguf_browse = AppButton(self.tr("Browse…"), icon_name="folder-open", compact=True, colors=controller.colors)

        def _browse_gguf() -> None:
            path, _ = QFileDialog.getOpenFileName(
                self,
                self.tr("Select GGUF Model"),
                str(self._val("llamacpp_model_path", "") or ""),
                self.tr("GGUF Models (*.gguf);;All Files (*)"),
            )
            if path:
                gguf_edit.setText(path)
                self._set("llamacpp_model_path", path)

        gguf_browse.clicked.connect(_browse_gguf)
        gguf_l.addWidget(gguf_edit, 1)
        gguf_l.addWidget(gguf_browse)
        self._add_row(c_llama, self.tr("GGUF model file"), gguf_wrap, key="llamacpp_model_path", keywords="gguf model llama.cpp")

        self._add_row(
            c_llama,
            self.tr("llama-server binary"),
            self._text("llamacpp_binary", self.tr("Auto-detect on PATH")),
            key="llamacpp_binary",
            keywords="llama-server binary path",
        )
        self._add_row(
            c_llama,
            self.tr("External server URL"),
            self._text("llamacpp_host", "http://127.0.0.1:8080"),
            key="llamacpp_host",
            desc=self.tr("Used when Managed mode is off (llama-server or llama-swap)."),
            keywords="llama-swap external url host",
        )

        model_wrap = QWidget()
        model_l = QHBoxLayout(model_wrap)
        model_l.setContentsMargins(0, 0, 0, 0)
        model_l.setSpacing(6)
        llama_model_edit = self._text("llamacpp_model", self.tr("Model ID for llama-swap"))
        fetch_btn = AppButton(self.tr("Fetch"), icon_name="refresh-cw", compact=True, colors=controller.colors)
        fetch_btn.clicked.connect(
            lambda: controller.refreshOpenaiModels(str(self._val("llamacpp_host", "") or "http://127.0.0.1:8080"), "")
        )
        model_l.addWidget(llama_model_edit, 1)
        model_l.addWidget(fetch_btn)
        self._add_row(
            c_llama,
            self.tr("External model ID"),
            model_wrap,
            key="llamacpp_model",
            keywords="llama-swap model id fetch",
        )

        ngl_spin = self._spin("llamacpp_gpu_layers", -1, 999)
        ngl_spin.setSpecialValueText(self.tr("All"))
        self._add_row(c_llama, self.tr("GPU offload layers"), ngl_spin, key="llamacpp_gpu_layers", keywords="gpu layers ngl cuda vulkan")

        self._add_row(c_llama, self.tr("Context size"), self._spin("llamacpp_ctx_size", 512, 131072), key="llamacpp_ctx_size", keywords="ctx context size")

        thr_spin = self._spin("llamacpp_threads", 0, 256)
        thr_spin.setSpecialValueText(self.tr("Auto"))
        self._add_row(c_llama, self.tr("CPU threads"), thr_spin, key="llamacpp_threads", keywords="threads cpu")

        status_row = QHBoxLayout()
        llama_status_lbl = QLabel(str(getattr(controller, "llamacppStatus", "stopped")))
        llama_status_lbl.setProperty("role", "muted")
        llama_status_lbl.setWordWrap(True)
        if hasattr(controller, "llamacppStatusChanged"):
            controller.llamacppStatusChanged.connect(
                lambda lbl=llama_status_lbl: lbl.setText(str(getattr(controller, "llamacppStatus", "stopped")))
            )
        start_llama_btn = AppButton(self.tr("Start / Test"), icon_name="play", compact=True, variant="primary", colors=controller.colors)
        start_llama_btn.clicked.connect(controller.startLlamaServer)
        stop_llama_btn = AppButton(self.tr("Stop"), icon_name="square", compact=True, variant="ghost", colors=controller.colors)
        stop_llama_btn.clicked.connect(controller.stopLlamaServer)
        status_row.addWidget(llama_status_lbl, 1)
        status_row.addWidget(start_llama_btn)
        status_row.addWidget(stop_llama_btn)
        c_llama.add_layout(status_row)
        self._col.addWidget(c_llama)

        c2 = Card(self.tr("Context & Glossary"))
        self._add_row(c2, self.tr("Enable game context prompt"), self._switch("game_context_enabled"), key="game_context_enabled")
        gloss = QPlainTextEdit(str(self._val("glossary_text", "") or ""))
        gloss.setPlaceholderText("source = target")
        gloss.setFixedHeight(90)
        gloss.textChanged.connect(lambda: self._set("glossary_text", gloss.toPlainText()))

        def _sync_gloss(g=gloss) -> None:
            if not g.hasFocus():
                val = str(self._val("glossary_text", "") or "")
                if g.toPlainText() != val:
                    g.blockSignals(True)
                    g.setPlainText(val)
                    g.blockSignals(False)

        self._syncers.append(_sync_gloss)
        c2.add_widget(QLabel(self.tr("Glossary rules (one per line):")))
        c2.add_widget(gloss)
        self._col.addWidget(c2)
        self._col.addStretch(1)


class OverlaySettingsView(_BaseSettingsView):
    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        c = Card(self.tr("GTK Layer-Shell Game Overlay"))
        modes = [("translation", "Translation only"), ("bilingual", "Bilingual"), ("source", "Source only")]
        self._add_row(c, self.tr("Overlay mode"), self._combo("overlay_mode", modes), key="overlay_mode")
        anchors = [("above", "Above region"), ("below", "Below region"), ("top", "Top"), ("bottom", "Bottom"), ("manual", "Manual"), ("inplace", "In-place")]
        self._add_row(c, self.tr("Anchor"), self._combo("overlay_anchor", anchors), key="overlay_anchor")
        self._add_row(c, self.tr("Click-through"), self._switch("overlay_click_through"), key="overlay_click_through")
        self._add_row(c, self.tr("Font size"), self._spin("overlay_font_pt", 8, 64, " pt"), key="overlay_font_pt")
        self._add_row(c, self.tr("Plate opacity"), self._dspin("overlay_plate_opacity", 0.0, 1.0), key="overlay_plate_opacity")
        self._add_row(c, self.tr("Max width %"), self._spin("overlay_max_width_pct", 10, 100, "%"), key="overlay_max_width_pct")
        self._add_row(c, self.tr("Max lines"), self._spin("overlay_max_lines", 1, 8), key="overlay_max_lines")
        self._add_row(c, self.tr("Show region edges"), self._switch("overlay_show_region_edges"), key="overlay_show_region_edges")
        sw_text = ColorSwatchButton(str(self._val("overlay_text_color", "") or ""))
        sw_text.colorChanged.connect(lambda col: self._set("overlay_text_color", col))
        self._syncers.append(lambda w=sw_text: w.set_color(str(self._val("overlay_text_color", "") or "")))
        self._add_row(c, self.tr("Text color"), sw_text, key="overlay_text_color")
        sw_plate = ColorSwatchButton(str(self._val("overlay_plate_color", "") or ""))
        sw_plate.colorChanged.connect(lambda col: self._set("overlay_plate_color", col))
        self._syncers.append(lambda w=sw_plate: w.set_color(str(self._val("overlay_plate_color", "") or "")))
        self._add_row(c, self.tr("Plate color"), sw_plate, key="overlay_plate_color")
        self._col.addWidget(c)
        self._col.addStretch(1)


class HotkeySettingsView(_BaseSettingsView):
    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        c = Card(self.tr("Keyboard Shortcuts"))
        self._add_row(c, self.tr("Global hotkey portal (Wayland)"), self._switch("global_hotkey"), key="global_hotkey")
        for key, label in (
            ("hotkey_capture", "Capture once"),
            ("hotkey_pause", "Start / Pause"),
            ("hotkey_overlay", "Toggle overlay"),
            ("hotkey_region", "Pick region"),
            ("hotkey_palette", "Command palette"),
            ("hotkey_minimize", "Minimize window"),
        ):
            hk = HotkeyEdit(str(self._val(key, "") or ""), colors=controller.colors)
            hk.shortcutChanged.connect(lambda seq, k=key: self._set(k, seq))
            hk.capturingChanged.connect(lambda active: controller.setHotkeyCaptureActive(bool(active)) if hasattr(controller, "setHotkeyCaptureActive") else None)
            self._syncers.append(lambda w=hk, k=key: w.set_shortcut(str(self._val(k, "") or ""), emit=False))
            self._add_row(c, self.tr(label), hk, key=key)
        self._col.addWidget(c)
        self._col.addStretch(1)


class AdvancedSettingsView(_BaseSettingsView):
    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        c = Card(self.tr("Text Hook & Network API"))
        backends = [("auto", "Auto"), ("lunahook", "LunaBridge"), ("textractor", "Textractor"), ("frida", "Frida"), ("ldpreload", "LD_PRELOAD"), ("websocket", "WebSocket")]
        self._add_row(c, self.tr("Hook backend"), self._combo("hook_backend", backends), key="hook_backend")
        self._add_row(c, self.tr("Hook flush interval"), self._spin("hook_flush_ms", 0, 2000, " ms"), key="hook_flush_ms")
        self._add_row(c, self.tr("WebSocket URL"), self._text("hook_ws_url"), key="hook_ws_url")
        self._add_row(c, self.tr("Skip OCR when hook attached"), self._switch("hook_skip_ocr_when_attached"), key="hook_skip_ocr_when_attached")
        self._add_row(c, self.tr("Enable local network API"), self._switch("network_enabled"), key="network_enabled")
        self._add_row(c, self.tr("Network API port"), self._spin("network_port", 1024, 65535), key="network_port")
        self._col.addWidget(c)
        self._col.addStretch(1)


class AboutSettingsView(_BaseSettingsView):
    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        from .... import __version__

        c = Card(self.tr("Crescent"), self.tr("Linux LunaTranslator alternative — OCR & Hook game translator."))
        c.add_widget(QLabel(f"{self.tr('Version: ')}{__version__}"))
        c.add_widget(QLabel(self.tr("Frontend: PySide6 Qt Widgets + QSS + GTK Layer-Shell overlay")))
        diag_btn = AppButton(self.tr("Open Diagnostics"), icon_name="bug", compact=True, colors=controller.colors)
        diag_btn.clicked.connect(lambda: controller.setCurrentPage(4))
        c.add_widget(diag_btn)
        self._col.addWidget(c)
        self._col.addStretch(1)
