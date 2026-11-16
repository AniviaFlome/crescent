"""Frame gate: decide when a captured frame is worth OCR'ing.

The naive loop OCRs on every timer tick, which pegs a core while a textbox
sits still. This gate only lets a frame through when it is *new* and has
settled for `stable_ticks` consecutive polls, and never OCRs the same frame
twice. Idle scenes cost one hash per tick and nothing else.
"""
from __future__ import annotations


class FrameGate:
    def __init__(self, stable_ticks: int = 2):
        self.stable_ticks = max(1, int(stable_ticks))
        self._last_hash: str | None = None
        self._stable = 0
        self._ocr_hash: str | None = None

    def offer(self, frame_hash: str) -> bool:
        """Feed a frame hash. True only when this frame should be OCR'd."""
        if frame_hash == self._last_hash:
            self._stable += 1
        else:
            self._last_hash = frame_hash
            self._stable = 0
            return False
        if self._stable < self.stable_ticks:
            return False
        if frame_hash == self._ocr_hash:
            return False
        self._ocr_hash = frame_hash
        return True

    def reset(self) -> None:
        self._last_hash = None
        self._stable = 0
        self._ocr_hash = None
