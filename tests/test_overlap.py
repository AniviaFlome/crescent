"""Overlap warnings: no false positives (niri/Wayland regression tests).

- The layer-shell plate is *centered* on the monitor for above/below/top/
  bottom anchors; only manual anchors at the region origin. The old math
  used x = region.x for every anchor, so a left-side region always
  "overlapped".
- A hidden overlay cannot be OCR'd: never warn for it.
- On Wayland Qt has no global window coordinates (frameGeometry ~ (0,0)),
  so the self-capture check must stay silent instead of warning everywhere.
"""
import pytest


@pytest.fixture
def controller(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    try:
        ctrl.processRequested.disconnect()
    except Exception:
        pass
    yield ctrl
    ctrl.shutdown()


def _stub_screen(monkeypatch, x=0, y=0, w=2560, h=1440):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QGuiApplication

    class _Geo:
        def __init__(self, rect):
            self._rect = rect

    class _Screen:
        def geometry(self):
            return QRect(x, y, w, h)

    stub = _Screen()
    monkeypatch.setattr(QGuiApplication, "screenAt", staticmethod(lambda *a, **k: stub))
    monkeypatch.setattr(QGuiApplication, "primaryScreen", staticmethod(lambda *a, **k: stub))
    return stub


def _setup(controller, monkeypatch, *, region, anchor, ox=0, oy=0, visible=True):
    _stub_screen(monkeypatch)
    controller.profile.region.x, controller.profile.region.y = region[0], region[1]
    controller.profile.region.w, controller.profile.region.h = region[2], region[3]
    controller.profile.overlay_anchor = anchor
    controller.profile.overlay_offset_x = ox
    controller.profile.overlay_offset_y = oy
    controller.profile.overlay_max_width_pct = 60
    controller.profile.overlay_max_lines = 4
    controller.profile.overlay_font_pt = 14
    controller._overlay_visible = visible
    controller._overlap_muted = False


def test_hidden_overlay_never_warns(controller, monkeypatch):
    # Manual anchor exactly on the region WOULD overlap — but hidden.
    _setup(controller, monkeypatch, region=(200, 200, 400, 120),
           anchor="manual", ox=0, oy=0, visible=False)
    assert controller._compute_overlap() is False


def test_manual_anchor_on_region_warns_when_visible(controller, monkeypatch):
    _setup(controller, monkeypatch, region=(200, 200, 400, 120),
           anchor="manual", ox=0, oy=0, visible=True)
    assert controller._compute_overlap() is True


def test_top_anchor_left_region_does_not_warn(controller, monkeypatch):
    # 2560-wide screen: centered plate spans 512..2048. A left-edge region
    # (0..400) never touches it, but the old x = region.x math claimed it did.
    _setup(controller, monkeypatch, region=(0, 0, 400, 120),
           anchor="top", ox=0, oy=0, visible=True)
    x, _y, w, _h = controller._overlay_rect_estimate()
    assert (x, w) == (512, 1536)
    assert controller._compute_overlap() is False


def test_top_anchor_centered_region_warns(controller, monkeypatch):
    _setup(controller, monkeypatch, region=(1000, 0, 400, 120),
           anchor="top", ox=0, oy=0, visible=True)
    assert controller._compute_overlap() is True


def test_above_anchor_default_clears_region(controller, monkeypatch):
    _setup(controller, monkeypatch, region=(200, 500, 400, 120),
           anchor="above", ox=0, oy=0, visible=True)
    assert controller._compute_overlap() is False


def test_app_overlap_disabled_on_wayland(controller, monkeypatch, qapp):
    from PySide6.QtWidgets import QWidget

    w = QWidget()
    w.setGeometry(0, 0, 800, 600)
    w.show()
    try:
        assert w.isVisible()
        controller.profile.region.x, controller.profile.region.y = 0, 0
        controller.profile.region.w, controller.profile.region.h = 400, 300
        controller._wayland = False
        assert controller._compute_app_overlap() is True
        controller._wayland = True
        assert controller._compute_app_overlap() is False
    finally:
        w.hide()
        w.deleteLater()
