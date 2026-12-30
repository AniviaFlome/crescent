"""Profiles & Text Hook page: profile CRUD, language/provider overrides, and Hook engine."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..components.buttons import AppButton
from ..components.controls import ChipLabel, ToggleSwitch
from ..components.layout import Card, PageHeader, SettingRow


class ProfilesPage(QWidget):
    """Per-game profile editor and Text Hook attachment panel."""

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self.setObjectName("profilesPage")
        self.setAccessibleName(self.tr("Profiles"))

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        hdr = PageHeader(
            self.tr("Profiles & Hooks"),
            self.tr("Per-game languages, capture regions, overlay overrides, and text hooking."),
        )
        new_btn = AppButton(self.tr("New profile"), icon_name="plus", variant="primary", compact=True, colors=controller.colors)
        new_btn.clicked.connect(self._create_profile)
        hdr.add_action(new_btn)
        root.addWidget(hdr)

        body = QHBoxLayout()
        body.setSpacing(14)

        # Left profile list
        left = QVBoxLayout()
        left.setSpacing(8)
        self._profile_list = QListWidget()
        self._profile_list.setObjectName("profilesList")
        self._profile_list.setSpacing(3)
        self._profile_list.setFixedWidth(210)
        self._profile_list.currentTextChanged.connect(self._on_profile_clicked)
        left.addWidget(self._profile_list, 1)

        btn_row = QHBoxLayout()
        self._dup_btn = AppButton(self.tr("Duplicate"), variant="ghost", compact=True, colors=controller.colors)
        self._dup_btn.clicked.connect(self._duplicate_profile)
        btn_row.addWidget(self._dup_btn)
        self._del_btn = AppButton(self.tr("Delete"), variant="ghost", compact=True, colors=controller.colors)
        self._del_btn.clicked.connect(self._delete_profile)
        btn_row.addWidget(self._del_btn)
        left.addLayout(btn_row)
        body.addLayout(left)

        # Right scrollable editor
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(12)

        # Basics Card
        basics = Card(self.tr("Profile basics"), self.tr("Override source/target languages and game executable."))
        self._src_combo = QComboBox()
        self._src_combo.activated.connect(lambda _i: self._set_prof_val("src_lang", self._combo_lang(self._src_combo)))
        basics.add_widget(SettingRow(self.tr("Source language"), self._src_combo))

        self._dst_combo = QComboBox()
        self._dst_combo.activated.connect(lambda _i: self._set_prof_val("dst_lang", self._combo_lang(self._dst_combo)))
        basics.add_widget(SettingRow(self.tr("Target language"), self._dst_combo))

        self._exe_edit = QLineEdit()
        self._exe_edit.setPlaceholderText(self.tr("e.g. game.exe or binary name for auto-switch"))
        self._exe_edit.editingFinished.connect(lambda: self._set_prof_val("game_exe", self._exe_edit.text().strip()))
        basics.add_widget(SettingRow(self.tr("Game executable"), self._exe_edit))

        self._auto_switch = ToggleSwitch(colors=controller.colors)
        self._auto_switch.toggled.connect(lambda v: self._ctrl.settings.setValue("profile_auto_switch", bool(v)))
        basics.add_widget(SettingRow(self.tr("Auto-switch profile by process"), self._auto_switch))
        col.addWidget(basics)

        # Hook Engine Card
        hook_card = Card(
            self.tr("Text Hook (LunaBridge / Textractor / Frida)"),
            self.tr("Attach to a running game process and select the dialogue text thread."),
        )
        status_row = QHBoxLayout()
        self._hook_status_chip = ChipLabel(self.tr("Detached"), tone="neutral")
        status_row.addWidget(self._hook_status_chip)
        self._hook_target_lbl = QLabel("")
        self._hook_target_lbl.setProperty("role", "mono")
        status_row.addWidget(self._hook_target_lbl, 1)
        attach_btn = AppButton(self.tr("Attach process…"), icon_name="terminal", variant="primary", compact=True, colors=controller.colors)
        attach_btn.clicked.connect(self._attach_prompt)
        status_row.addWidget(attach_btn)
        detach_btn = AppButton(self.tr("Detach"), variant="ghost", compact=True, colors=controller.colors)
        detach_btn.clicked.connect(lambda: getattr(self._ctrl, "detachHook", lambda: None)())
        status_row.addWidget(detach_btn)
        hook_card.add_layout(status_row)

        self._thread_list = QListWidget()
        self._thread_list.setMinimumHeight(140)
        self._thread_list.itemClicked.connect(self._select_thread)
        hook_card.add_widget(self._thread_list)

        hcode_row = QHBoxLayout()
        self._hcode_edit = QLineEdit()
        self._hcode_edit.setPlaceholderText(self.tr("Custom H-code (e.g. /HQN-1C@...)"))
        hcode_row.addWidget(self._hcode_edit, 1)
        apply_h = AppButton(self.tr("Insert H-code"), compact=True, colors=controller.colors)
        apply_h.clicked.connect(self._insert_hcode)
        hcode_row.addWidget(apply_h)
        hook_card.add_layout(hcode_row)
        col.addWidget(hook_card)

        col.addStretch(1)
        scroll.setWidget(content)
        body.addWidget(scroll, 1)

        root.addLayout(body, 1)

        # Save / Discard footer
        footer = QHBoxLayout()
        self._dirty_lbl = QLabel("")
        self._dirty_lbl.setProperty("role", "warning")
        footer.addWidget(self._dirty_lbl)
        footer.addStretch(1)
        self._discard_btn = AppButton(self.tr("Discard"), variant="ghost", compact=True, colors=controller.colors)
        self._discard_btn.clicked.connect(self._ctrl.profileEditor.discard)
        footer.addWidget(self._discard_btn)
        self._save_btn = AppButton(self.tr("Save profile"), variant="primary", compact=True, colors=controller.colors)
        self._save_btn.clicked.connect(self._save_profile)
        footer.addWidget(self._save_btn)
        root.addLayout(footer)

        self._ctrl.profiles.changed.connect(self.refresh)
        self._ctrl.stateChanged.connect(self.refresh)
        self._ctrl.profileEditor.valuesChanged.connect(self.refresh)
        self._ctrl.profileEditor.dirtyChanged.connect(self.refresh)
        self.refresh()

    @staticmethod
    def _combo_lang(combo: QComboBox) -> str:
        idx = combo.currentIndex()
        if idx == 0:
            return ""
        text = combo.itemText(idx)
        return "auto" if text.lower() == "auto" else text

    def _set_prof_val(self, key: str, value) -> None:
        self._ctrl.profileEditor.setValue(key, value)

    def _save_profile(self) -> None:
        self._ctrl.profileEditor.save()
        self._ctrl.toastRequested.emit(self.tr("Profile saved"))

    def _on_profile_clicked(self, name: str) -> None:
        if name and name != self._ctrl.activeProfile:
            self._ctrl.switchProfile(name)

    def _create_profile(self) -> None:
        name, ok = QInputDialog.getText(self, self.tr("New profile"), self.tr("Profile name:"))
        if ok and name.strip():
            self._ctrl.createProfile(name.strip())

    def _duplicate_profile(self) -> None:
        src = self._ctrl.activeProfile
        name, ok = QInputDialog.getText(self, self.tr("Duplicate profile"), self.tr("New name:"), text=f"{src}-copy")
        if ok and name.strip():
            fn = getattr(self._ctrl, "duplicateProfile", None)
            if callable(fn):
                fn(src, name.strip())

    def _delete_profile(self) -> None:
        name = self._ctrl.activeProfile
        if name == "default":
            return
        reply = QMessageBox.question(
            self,
            self.tr("Delete profile"),
            f"{self.tr('Delete profile')} '{name}'?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._ctrl.deleteProfile(name)

    def _attach_prompt(self) -> None:
        pid_text, ok = QInputDialog.getText(self, self.tr("Attach process"), self.tr("PID or process name:"))
        if ok and pid_text.strip():
            fn = getattr(self._ctrl, "attachHook", None)
            if callable(fn):
                fn(pid_text.strip())

    def _select_thread(self, item: QListWidgetItem) -> None:
        tid = item.data(Qt.ItemDataRole.UserRole)
        fn = getattr(self._ctrl, "selectHookThread", None)
        if callable(fn) and tid is not None:
            fn(tid)

    def _insert_hcode(self) -> None:
        code = self._hcode_edit.text().strip()
        fn = getattr(self._ctrl, "insertHookCode", None)
        if callable(fn) and code:
            fn(code)

    def refresh(self) -> None:
        names = list(self._ctrl.profiles.names or [])
        self._profile_list.blockSignals(True)
        cur_items = [self._profile_list.item(i).text() for i in range(self._profile_list.count())]
        if cur_items != names:
            self._profile_list.clear()
            self._profile_list.addItems(names)
        active = str(self._ctrl.activeProfile or "")
        matches = self._profile_list.findItems(active, Qt.MatchFlag.MatchExactly)
        if matches:
            self._profile_list.setCurrentItem(matches[0])
        self._profile_list.blockSignals(False)
        self._del_btn.setEnabled(active != "default")

        vals = self._ctrl.profileEditor.values or {}
        langs = list(self._ctrl.languages or [])
        self._src_combo.blockSignals(True)
        if self._src_combo.count() == 0:
            self._src_combo.addItems([self.tr("Inherit"), self.tr("Auto")] + langs)
        src = str(vals.get("src_lang") or "")
        self._src_combo.setCurrentIndex(0 if not src else (1 if src.lower() == "auto" else max(0, self._src_combo.findText(src))))
        self._src_combo.blockSignals(False)

        self._dst_combo.blockSignals(True)
        if self._dst_combo.count() == 0:
            self._dst_combo.addItems([self.tr("Inherit")] + langs)
        dst = str(vals.get("dst_lang") or "")
        self._dst_combo.setCurrentIndex(0 if not dst else max(0, self._dst_combo.findText(dst)))
        self._dst_combo.blockSignals(False)

        if not self._exe_edit.hasFocus():
            self._exe_edit.setText(str(vals.get("game_exe") or ""))
        self._auto_switch.setChecked(bool((self._ctrl.settings.values or {}).get("profile_auto_switch", True)))

        # Hook status
        attached = bool(getattr(self._ctrl, "hookAttached", False))
        self._hook_status_chip.setText(self.tr("Attached") if attached else self.tr("Detached"))
        self._hook_status_chip.set_tone("success" if attached else "neutral")
        self._hook_target_lbl.setText(str(getattr(self._ctrl, "hookStatusText", "") or ""))

        dirty = bool(self._ctrl.profileEditor.dirty)
        self._dirty_lbl.setText(self.tr("Unsaved profile changes") if dirty else "")
        self._save_btn.setEnabled(dirty)
        self._discard_btn.setEnabled(dirty)
