"""Tear host bridge for Crescent's Qt Widgets UiShell + FloatingReaderWindow.

Drives the real ``UiShell``, ``FloatingReaderWindow``, ``ControlWindow``, and
``AppController`` (with a fake overlay sink) over JSON lines on stdin/stdout.
Uses one warm ``QApplication`` + ``AppController`` + ``UiShell`` reset on each
``open`` so 300+ seeded trials run fast without Qt timer churn.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

BUG_DUPLICATE_OVERLAY = "duplicate-overlay"


class _FakeOverlay:
    def __init__(self) -> None:
        self.shown: list[tuple[str, str, str]] = []
        self.hidden: int = 0

    def show_text(self, src: str, dst: str, provider: str) -> None:
        self.shown.append((src, dst, provider))

    def hide(self) -> None:
        self.hidden += 1


class _ShellHarness:
    def __init__(self) -> None:
        from PySide6.QtWidgets import QApplication

        from crescent.capture import portal as portal_mod
        from crescent.ui.controller import AppController
        from crescent.ui.theme import load_fonts
        from crescent.ui.widgets.shell import UiShell

        # Avoid slow GStreamer/PipeWire probes when tear visits DiagnosticsPage.
        portal_mod.diagnose = lambda: {"available": False, "error": "offscreen tear harness"}

        self._tmpdir = tempfile.TemporaryDirectory(prefix="crescent-tear-ui-")
        cfg_dir = Path(self._tmpdir.name) / "crescent"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "config.json").write_text(
            json.dumps(
                {
                    "onboarding_completed": True,
                    "onboarding_done": True,
                    "onboarding_wizard_version": 1,
                    "config_version": 2,
                    "ui_start_compact": True,
                }
            ),
            encoding="utf-8",
        )
        os.environ["XDG_CONFIG_HOME"] = self._tmpdir.name

        self.app = QApplication.instance() or QApplication([])
        load_fonts()
        self.ctrl = AppController(headless=True)
        self.ctrl.processRequested.disconnect()
        self._orig_set_suppressed = self.ctrl.setOverlaySuppressed
        self.overlay = _FakeOverlay()
        self.ctrl.overlay = self.overlay
        self.shell = UiShell(self.ctrl, app=self.app, gui_mode=True)
        self.app.processEvents()

    def _noop_suppress(self, _suppressed: bool) -> None:
        pass

    def open_trial(self, bug: str | None) -> None:
        if bug == BUG_DUPLICATE_OVERLAY:
            self.ctrl.setOverlaySuppressed = self._noop_suppress
            self.ctrl._overlay_suppressed_by_reader = False
        else:
            self.ctrl.setOverlaySuppressed = self._orig_set_suppressed

        self.overlay.shown.clear()
        self.overlay.hidden = 0
        self.ctrl._overlay_visible = False
        self.ctrl._overlay_user_forced = False
        self.ctrl._overlay_suppressed_by_reader = False
        self.ctrl._shown = ("", "", "")
        self.ctrl._last_src = ""
        self.ctrl._last_dst = ""
        self.ctrl.setInputMode("ocr")
        vals = self.ctrl.settings.values or {}
        defaults = {
            "live_show_source": True,
            "overlay_mode": "bilingual",
            "reader_toolbar_locked": False,
            "reader_always_on_top": True,
            "reader_bg_transparent": False,
            "reader_opacity": 0.88,
            "history_limit": 200,
        }
        changed = False
        for k, v in defaults.items():
            if vals.get(k) != v:
                self.ctrl.settings.setValue(k, v)
                changed = True
        if changed or self.ctrl.settings.dirty:
            self.ctrl.settings.save()
        self.shell.reader._hovered = False
        self.shell.reader._menu_open = False
        self.shell.reader._hide_timer.stop()
        self.shell.reader._unlock_resize_timer.stop()
        self.shell.reader._cancel_edit()
        self.shell.show_reader()
        self.shell.reader._unlock_resize()
        self.app.processEvents()

    def act(self, action: dict) -> dict:
        op = action.get("op")
        reader = self.shell.reader
        control = self.shell.control
        if op == "expand":
            page = int(action.get("page", 0))
            self.shell.show_control(page)
        elif op == "compact":
            control.header._compact_btn.click()
        elif op == "toggle_source":
            reader._action_widgets["toggle_source"].click()
        elif op == "toggle_lock":
            reader._action_widgets["lock_toolbar"].click()
        elif op == "toggle_transparent":
            reader._toggle_transparent()
        elif op == "set_opacity":
            reader._set_opacity(float(action.get("value", 0.88)))
        elif op == "cycle_mode":
            reader._action_widgets["input_mode"].click()
        elif op == "inline_edit":
            if self.ctrl.lastDst:
                reader._begin_edit()
                reader._edit_input.setText(str(action.get("text", "Edited")))
                reader._save_edit()
        elif op == "edit_setting":
            self.ctrl.settings.setValue(
                str(action.get("key", "history_limit")),
                action.get("value", 250),
            )
        elif op == "discard_settings":
            self.ctrl.settings.revert()
        elif op == "save_settings":
            self.ctrl.settings.save()
        elif op == "hover_enter":
            reader._hovered = True
            reader._hide_timer.stop()
            reader._toolbar.show()
            reader._text_actions.show()
        elif op == "hover_leave":
            reader._hovered = False
            reader._text_actions.hide()
            reader._auto_hide_toolbar()
        elif op == "deliver_translation":
            src = str(action.get("src", "こんにちは"))
            dst = str(action.get("dst", "Hello"))
            self.ctrl._last_src = src
            self.ctrl._last_dst = dst
            self.ctrl._overlay_text(src, dst, "google")
            self.ctrl.translationReady.emit()
        elif op == "toggle_overlay":
            self.ctrl.toggleOverlay()
        elif op == "minimize":
            self.shell.minimize_active_window()
        elif op == "activate":
            self.shell.activate_active_window()
        else:
            raise ValueError(f"unknown op: {op!r}")
        self.app.processEvents()
        return {"ok": True, "op": op}

    def snapshot(self) -> dict[str, object]:
        from PySide6.QtCore import Qt

        reader = self.shell.reader
        control = self.shell.control
        vals = self.ctrl.settings.values or {}
        src_btn = reader._action_widgets["toggle_source"]
        lock_btn = reader._action_widgets["lock_toolbar"]
        nav3 = control.sidebar._buttons[3]
        minimized = bool(reader.windowState() & Qt.WindowState.WindowMinimized)
        return {
            "readerVisible": bool(reader.isVisible() and not minimized),
            "controlVisible": bool(control.isVisible()),
            "currentPage": int(self.ctrl.currentPage),
            "compactActive": bool(self.shell._compact_active),
            "inputMode": str(self.ctrl.inputMode or "ocr"),
            "overlayVisible": bool(self.ctrl.overlayVisible),
            "overlaySuppressed": bool(self.ctrl._overlay_suppressed_by_reader),
            "overlayUserForced": bool(self.ctrl._overlay_user_forced),
            "overlayMode": str(vals.get("overlay_mode", "translation")),
            "hasTranslation": bool(self.ctrl.lastDst),
            "liveShowSource": bool(vals.get("live_show_source", True)),
            "readerToggleSourceChecked": bool(src_btn.isChecked()),
            "readerSourceVisible": bool(not reader._src_label.isHidden()),
            "readerToolbarLocked": bool(vals.get("reader_toolbar_locked", False)),
            "readerLockChecked": bool(lock_btn.isChecked()),
            "readerBgTransparent": bool(vals.get("reader_bg_transparent", False)),
            "readerOpacity": round(float(vals.get("reader_opacity", 0.88)), 2),
            "readerHasShadow": bool(reader._dst_label.graphicsEffect() is not None),
            "toolbarVisible": bool(not reader._toolbar.isHidden()),
            "hovered": bool(reader._hovered),
            "settingsDirty": bool(self.ctrl.settings.dirty),
            "settingsNavHasDot": bool("•" in nav3.text()),
            "readerIsDialog": bool(reader.windowFlags() & Qt.WindowType.Dialog),
            "readerWindowTitle": str(reader.windowTitle()),
        }

    def close(self) -> None:
        self.shell.close_all()
        self.ctrl.shutdown()
        self._tmpdir.cleanup()


def _serve() -> None:
    harness = _ShellHarness()
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
                op = req.get("op")
                if op == "open":
                    harness.open_trial(req.get("bug"))
                    reply: object = None
                elif op == "act":
                    reply = harness.act(req["action"])
                elif op == "observe":
                    reply = None
                else:
                    raise ValueError(f"unknown request op: {op!r}")
                out = {"ok": True, "reply": reply, "snapshot": harness.snapshot()}
            except Exception as exc:
                out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            sys.stdout.write(json.dumps(out) + "\n")
            sys.stdout.flush()
    finally:
        harness.close()


if __name__ == "__main__":
    _serve()
