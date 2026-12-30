"""Tests for the subtle SmoothScrollFilter event filter."""
from __future__ import annotations

from PySide6.QtCore import QEventLoop, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QScrollArea, QWidget

from crescent.ui.widgets.components.smooth_scroll import SmoothScrollFilter


def _wheel_event(
    *,
    angle_y: int = -120,
    angle_x: int = 0,
    pixel_y: int = 0,
    pixel_x: int = 0,
    mods: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> QWheelEvent:
    return QWheelEvent(
        QPointF(20, 20),
        QPointF(20, 20),
        QPoint(pixel_x, pixel_y),
        QPoint(angle_x, angle_y),
        Qt.MouseButton.NoButton,
        mods,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )


def _wait_ms(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _make_scroll_area(height: int = 200, content_height: int = 1200) -> QScrollArea:
    area = QScrollArea()
    area.resize(300, height)
    content = QWidget()
    content.setFixedSize(280, content_height)
    area.setWidget(content)
    area.show()
    return area


def test_scroll_area_smooth_scroll_and_accumulate(qapp):
    flt = SmoothScrollFilter(duration_ms=110, step_px=64.0)
    area = _make_scroll_area()
    try:
        sb = area.verticalScrollBar()
        assert sb.value() == 0

        handled = flt.eventFilter(area.viewport(), _wheel_event(angle_y=-120))
        assert handled is True

        # Accumulate a second notch mid-animation.
        handled2 = flt.eventFilter(area.viewport(), _wheel_event(angle_y=-120))
        assert handled2 is True

        _wait_ms(160)
        assert sb.value() == 128
    finally:
        flt.stop_all()
        area.close()


def test_direction_reversal_resets_from_current_value(qapp):
    flt = SmoothScrollFilter(duration_ms=110, step_px=64.0)
    area = _make_scroll_area()
    try:
        sb = area.verticalScrollBar()
        sb.setValue(200)
        assert flt.eventFilter(area.viewport(), _wheel_event(angle_y=-120)) is True
        # Reverse immediately; target should be based on current value (200), not 264.
        assert flt.eventFilter(area.viewport(), _wheel_event(angle_y=120)) is True
        _wait_ms(160)
        assert sb.value() < 200
    finally:
        flt.stop_all()
        area.close()


def test_trackpad_pixel_delta_passes_through(qapp):
    flt = SmoothScrollFilter(duration_ms=110, step_px=64.0)
    area = _make_scroll_area()
    try:
        ev = _wheel_event(angle_y=-120, pixel_y=-24)
        assert flt.eventFilter(area.viewport(), ev) is False
    finally:
        flt.stop_all()
        area.close()


def test_boundary_event_bubbles_out(qapp):
    flt = SmoothScrollFilter(duration_ms=110, step_px=64.0)
    area = _make_scroll_area()
    try:
        sb = area.verticalScrollBar()
        sb.setValue(sb.minimum())
        # Scrolling up at top should not be intercepted.
        assert flt.eventFilter(area.viewport(), _wheel_event(angle_y=120)) is False

        sb.setValue(sb.maximum())
        # Scrolling down at bottom should not be intercepted.
        assert flt.eventFilter(area.viewport(), _wheel_event(angle_y=-120)) is False
    finally:
        flt.stop_all()
        area.close()


def test_list_widget_switches_to_scroll_per_pixel(qapp):
    flt = SmoothScrollFilter(duration_ms=110, step_px=64.0)
    lw = QListWidget()
    lw.resize(240, 140)
    for i in range(40):
        lw.addItem(f"Row {i}")
    lw.show()
    try:
        assert lw.verticalScrollMode() != QAbstractItemView.ScrollMode.ScrollPerPixel
        assert flt.eventFilter(lw.viewport(), _wheel_event(angle_y=-120)) is True
        assert lw.verticalScrollMode() == QAbstractItemView.ScrollMode.ScrollPerPixel
        _wait_ms(160)
        assert lw.verticalScrollBar().value() > 0
    finally:
        flt.stop_all()
        lw.close()


def test_slider_pressed_cancels_animation(qapp):
    flt = SmoothScrollFilter(duration_ms=200, step_px=120.0)
    area = _make_scroll_area()
    try:
        sb = area.verticalScrollBar()
        assert flt.eventFilter(area.viewport(), _wheel_event(angle_y=-120)) is True
        sb.sliderPressed.emit()
        val_after_cancel = sb.value()
        _wait_ms(260)
        assert sb.value() == val_after_cancel
    finally:
        flt.stop_all()
        area.close()
