"""Reusable QSS-styled Qt Widgets primitives for Crescent."""
from __future__ import annotations

from .buttons import AppButton, IconButton, ResetButton
from .capture_preview import CapturePreviewWidget
from .controls import (
    Badge,
    ChipLabel,
    ColorSwatchButton,
    HotkeyEdit,
    LanguageChipButton,
    SecretLineEdit,
    StatusDot,
    ToggleSwitch,
)
from .layout import (
    Banner,
    Card,
    Divider,
    EmptyState,
    PageHeader,
    SectionLabel,
    SettingRow,
)
from .sparkline import SparklineWidget
from .toast import ToastHost

__all__ = [
    "AppButton",
    "Badge",
    "Banner",
    "CapturePreviewWidget",
    "Card",
    "ChipLabel",
    "ColorSwatchButton",
    "Divider",
    "EmptyState",
    "HotkeyEdit",
    "IconButton",
    "LanguageChipButton",
    "PageHeader",
    "ResetButton",
    "SecretLineEdit",
    "SectionLabel",
    "SettingRow",
    "SparklineWidget",
    "StatusDot",
    "ToastHost",
    "ToggleSwitch",
]
