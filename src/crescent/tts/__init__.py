"""TTS package."""
from __future__ import annotations

from .speak import (
    SpeakResult,
    available,
    available_engines,
    speak,
    speak_with_result,
    stop,
)
from .voices import (
    PiperVoiceManager,
    discover_voices,
    piper_manager_snapshot,
    voice_snapshot,
)

__all__ = [
    "PiperVoiceManager",
    "SpeakResult",
    "available",
    "available_engines",
    "discover_voices",
    "piper_manager_snapshot",
    "speak",
    "speak_with_result",
    "stop",
    "voice_snapshot",
]
