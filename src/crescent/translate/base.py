"""Translator base types."""
from __future__ import annotations

from dataclasses import dataclass


class TranslateError(RuntimeError):
    pass


@dataclass
class TranslateResult:
    text: str
    provider: str


class Translator:
    name: str = "base"

    def translate(self, text: str, src: str = "Japanese", dst: str = "English",
                  context: list[str] | None = None) -> TranslateResult:
        raise NotImplementedError
