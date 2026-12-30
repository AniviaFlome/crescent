"""Quick ad-hoc translation dialog (text, clipboard, file, image, screen area)."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout

from ..components.buttons import AppButton


class QuickTranslateDialog(QDialog):
    """Fast ad-hoc translation for clipboard, typed text, images, and files."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("quickTranslatePanel")
        self.setWindowTitle(self.tr("Quick Translate"))
        self.resize(520, 360)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        quick_row = QHBoxLayout()
        for label, icon, fn in (
            ("Clipboard", "copy", controller.readClipboard),
            ("Image…", "image", controller.translateImageDialog),
            ("File…", "folder-open", controller.translateFileDialog),
            ("Screen area…", "crop", controller.translateRegionDialog),
        ):
            b = AppButton(self.tr(label), icon_name=icon, variant="ghost", compact=True, colors=controller.colors)
            b.clicked.connect(fn)
            quick_row.addWidget(b)
        quick_row.addStretch(1)
        root.addLayout(quick_row)

        root.addWidget(QLabel(self.tr("Source text")))
        self._src = QPlainTextEdit()
        self._src.setPlaceholderText(self.tr("Paste or type text to translate…"))
        self._src.setMinimumHeight(90)
        root.addWidget(self._src, 1)

        root.addWidget(QLabel(self.tr("Translation")))
        self._dst = QPlainTextEdit()
        self._dst.setReadOnly(True)
        self._dst.setMinimumHeight(90)
        root.addWidget(self._dst, 1)

        bottom = QHBoxLayout()
        copy_btn = AppButton(self.tr("Copy result"), icon_name="copy", variant="ghost", compact=True, colors=controller.colors)
        copy_btn.clicked.connect(lambda: controller.copyText(self._dst.toPlainText()))
        bottom.addWidget(copy_btn)
        bottom.addStretch(1)
        close_btn = AppButton(self.tr("Close"), variant="ghost", compact=True, colors=controller.colors)
        close_btn.clicked.connect(self._close_panel)
        bottom.addWidget(close_btn)
        go_btn = AppButton(self.tr("Translate"), icon_name="languages", variant="primary", compact=True, colors=controller.colors)
        go_btn.clicked.connect(self._translate)
        bottom.addWidget(go_btn)
        root.addLayout(bottom)

        controller.translationReady.connect(self._sync_result)

    def _translate(self) -> None:
        text = self._src.toPlainText().strip()
        if not text:
            return
        fn = getattr(self._ctrl, "translateText", None)
        if callable(fn):
            fn(text)

    def _sync_result(self) -> None:
        if self.isVisible() and self._ctrl.lastDst:
            self._dst.setPlainText(str(self._ctrl.lastDst))

    def _close_panel(self) -> None:
        fn = getattr(self._ctrl, "closeQuickTranslate", None)
        if callable(fn):
            fn()
        self.hide()

    def closeEvent(self, event) -> None:
        fn = getattr(self._ctrl, "closeQuickTranslate", None)
        if callable(fn):
            fn()
        super().closeEvent(event)
