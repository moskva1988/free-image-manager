"""Zoom gestures for the previews that zoom in fixed steps (sheet, page).

A mouse wheel notch is 120 units and gives one step; a trackpad sends many
small ones, which are added up so that it does not run through all the steps
at once. A pinch (macOS native gesture) is added up the same way.
"""

from __future__ import annotations

from PyQt5.QtCore import QEvent, Qt

WHEEL_NOTCH = 120
PINCH_STEP = 0.18       # the pinch grows by this much for one zoom step


class ZoomSteps:
    def __init__(self):
        self._wheel = 0
        self._pinch = 0.0

    def wheel(self, event) -> int:
        """Steps (+ in, − out) for a Ctrl/⌘ + wheel event."""
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta == 0:
            return 0
        if (delta > 0) != (self._wheel > 0):
            self._wheel = 0
        self._wheel += delta
        steps = int(self._wheel / WHEEL_NOTCH)
        self._wheel -= steps * WHEEL_NOTCH
        return steps

    def pinch(self, event) -> int | None:
        """Steps for a native gesture event; None when it is not a pinch."""
        if event.type() != QEvent.NativeGesture:
            return None
        kind = event.gestureType()
        if kind == Qt.BeginNativeGesture or kind == Qt.EndNativeGesture:
            self._pinch = 0.0
            return None
        if kind != Qt.ZoomNativeGesture:
            return None
        self._pinch += event.value()
        steps = int(self._pinch / PINCH_STEP)
        self._pinch -= steps * PINCH_STEP
        return steps

    def apply(self, steps: int, zoom_step, anchor):
        for _ in range(abs(steps)):
            zoom_step(1 if steps > 0 else -1, anchor)
