"""Screen region geometry."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Region:
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (int(self.x), int(self.y), int(self.w), int(self.h))

    def valid(self) -> bool:
        return self.w > 10 and self.h > 10
