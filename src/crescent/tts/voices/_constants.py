"""Shared constants, error types, and locks for the TTS voices package."""
from __future__ import annotations

import re
import threading

MISSING_EDGE_TTS_MESSAGE = (
    "edge-tts is not installed — enable the optional edge-tts extra "
    "via Crescent 'tts' extra or Nix variant withTts, then retry."
)
PIPER_MISSING_MESSAGE = (
    "Piper is not installed — install Piper to use Piper voice models, or "
    "choose eSpeak NG / spd-say."
)
PIPER_MISSING_DEPENDENCY_MESSAGE = PIPER_MISSING_MESSAGE
EDGE_TTS_MISSING_DEPENDENCY_MESSAGE = MISSING_EDGE_TTS_MESSAGE
DEFAULT_PIPER_BASE_URL = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main"
)
LOCAL_ENGINES = ("espeak-ng", "espeak", "spd-say", "piper")
_MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
_MAX_CONFIG_BYTES = 4 * 1024 * 1024
_MAX_DISCOVERY_OUTPUT = 2 * 1024 * 1024
_VOICE_CACHE_TTL = 60.0
_VOICE_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
_VOICE_CACHE_LOCK = threading.Lock()
_ACTIVE_DOWNLOAD_LOCK = threading.Lock()
_ACTIVE_DOWNLOADS: set[str] = set()
_PIPER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

# A small, stable set of online voices advertised by edge-tts.  Discovery is
# deliberately offline: the edge_tts package's list_voices() is async and
# performs a network request, so Crescent exposes this known list when the
# optional package is present and lets playback use any configured voice id.
KNOWN_EDGE_VOICES: tuple[tuple[str, str, str, str], ...] = (
    ("en-US-AriaNeural", "Aria", "en-US", "F"),
    ("en-US-GuyNeural", "Guy", "en-US", "M"),
    ("en-GB-SoniaNeural", "Sonia", "en-GB", "F"),
    ("en-GB-RyanNeural", "Ryan", "en-GB", "M"),
    ("ja-JP-NanamiNeural", "Nanami", "ja-JP", "F"),
    ("ja-JP-KeitaNeural", "Keita", "ja-JP", "M"),
    ("zh-CN-XiaoxiaoNeural", "Xiaoxiao", "zh-CN", "F"),
    ("zh-CN-YunxiNeural", "Yunxi", "zh-CN", "M"),
    ("ko-KR-SunHiNeural", "SunHi", "ko-KR", "F"),
    ("ko-KR-InJoonNeural", "InJoon", "ko-KR", "M"),
    ("es-ES-ElviraNeural", "Elvira", "es-ES", "F"),
    ("fr-FR-DeniseNeural", "Denise", "fr-FR", "F"),
    ("de-DE-KatjaNeural", "Katja", "de-DE", "F"),
    ("it-IT-ElsaNeural", "Elsa", "it-IT", "F"),
    ("pt-BR-FranciscaNeural", "Francisca", "pt-BR", "F"),
    ("ru-RU-SvetlanaNeural", "Svetlana", "ru-RU", "F"),
    ("tr-TR-EmelNeural", "Emel", "tr-TR", "F"),
)


class PiperVoiceError(RuntimeError):
    """Actionable Piper voice-manager failure."""


class PiperVoiceCancelled(PiperVoiceError):
    """A Piper model download/import was cancelled before completion."""


# Compatibility alias used by the worker cancellation path.
PiperCancelled = PiperVoiceCancelled
