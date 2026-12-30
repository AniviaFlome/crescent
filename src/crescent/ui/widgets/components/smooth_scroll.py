"""Subtle, snappy smooth-scrolling event filter for Qt scroll areas and lists."""
from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    Qt,
    QVariantAnimation,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QScrollBar,
    QWidget,
)


class SmoothScrollFilter(QObject):
    """Application-level wheel filter that softens notched mouse-wheel steps.

    Tuned intentionally tight (short duration, OutCubic easing, moderate step)
    so scrolling feels smooth without floaty lag. Trackpad pixel-delta events
    and Ctrl/Alt-modified wheel events pass through untouched.
    """

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        duration_ms: int = 110,
        step_px: float = 64.0,
    ) -> None:
        super().__init__(parent)
        self._duration_ms = max(1, int(duration_ms))
        self._step_px = float(step_px)
        self._anims: dict[QScrollBar, QVariantAnimation] = {}
        self._targets: dict[QScrollBar, float] = {}
        self._hooked: set[QScrollBar] = set()

    def _hook_scrollbar(self, sb: QScrollBar) -> None:
        if sb in self._hooked:
            return
        self._hooked.add(sb)
        sb.sliderPressed.connect(lambda bar=sb: self._cancel(bar))
        sb.destroyed.connect(lambda _obj=None, bar=sb: self._forget(bar))

    def _cancel(self, sb: QScrollBar) -> None:
        anim = self._anims.get(sb)
        if anim is not None:
            anim.stop()
        self._targets.pop(sb, None)

    def _forget(self, sb: QScrollBar) -> None:
        self._anims.pop(sb, None)
        self._targets.pop(sb, None)
        self._hooked.discard(sb)

    def stop_all(self) -> None:
        for anim in list(self._anims.values()):
            anim.stop()
        self._anims.clear()
        self._targets.clear()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.Wheel:
            return False

        if not isinstance(obj, QWidget):
            return False
        area = obj.parent()
        if not isinstance(area, QAbstractScrollArea) or area.viewport() is not obj:
            return False

        mods = event.modifiers()
        if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return False

        # Leave high-resolution trackpad scrolling completely native.
        if not event.pixelDelta().isNull():
            return False

        angle = event.angleDelta()
        if angle.isNull():
            return False

        use_horiz = bool(mods & Qt.KeyboardModifier.ShiftModifier) or (
            angle.x() != 0 and angle.y() == 0
        )
        sb = area.horizontalScrollBar() if use_horiz else area.verticalScrollBar()
        if sb is None or sb.maximum() <= sb.minimum():
            return False

        raw_delta = angle.x() if (use_horiz and angle.x() != 0) else angle.y()
        if raw_delta == 0:
            return False

        # Scroll items by pixel so list widgets glide instead of jumping rows.
        if isinstance(area, QAbstractItemView):
            if use_horiz:
                if area.horizontalScrollMode() != QAbstractItemView.ScrollMode.ScrollPerPixel:
                    area.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            elif area.verticalScrollMode() != QAbstractItemView.ScrollMode.ScrollPerPixel:
                area.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

        step = -(raw_delta / 120.0) * self._step_px
        cur = float(sb.value())
        min_v = float(sb.minimum())
        max_v = float(sb.maximum())

        anim = self._anims.get(sb)
        running = anim is not None and anim.state() == QVariantAnimation.State.Running
        prev_target = self._targets.get(sb, cur) if running else cur

        # If already at the boundary and trying to scroll further out (with no
        # active animation heading away from it), let the wheel event bubble.
        if not running and ((cur <= min_v and step < 0) or (cur >= max_v and step > 0)):
            return False

        # Accumulate when continuing in the same direction; reset immediately on reversal.
        same_dir = running and (
            (step > 0 and prev_target >= cur) or (step < 0 and prev_target <= cur)
        )
        base = prev_target if same_dir else cur
        target = max(min_v, min(max_v, base + step))

        if target == cur and not running:
            return False

        self._hook_scrollbar(sb)
        self._targets[sb] = target

        if anim is None:
            anim = QVariantAnimation(self)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(lambda val, bar=sb: bar.setValue(round(float(val))))
            self._anims[sb] = anim
        else:
            anim.stop()

        anim.setDuration(self._duration_ms)
        anim.setStartValue(cur)
        anim.setEndValue(target)
        anim.start()
        event.accept()
        return True
