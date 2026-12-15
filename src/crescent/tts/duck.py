"""PipeWire/PulseAudio audio ducking during TTS playback (stdlib + pactl)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from contextlib import contextmanager

_TTS_STREAM_NAMES = frozenset({
    "pw-cat",
    "pw-play",
    "paplay",
    "aplay",
    "espeak",
    "espeak-ng",
    "speech-dispatcher",
    "speech-dispatcher-dummy",
    "spd-say",
    "piper",
    "edge-tts",
    "edge_tts",
    "ffplay",
    "mpg123",
})

_DUCK_LOCK = threading.Lock()
_DUCKED: dict[int, tuple[int, int]] = {}  # sink_input_id -> (original_volume_pct, refcount)


def _is_tts_stream(props: dict) -> bool:
    for key in ("application.process.binary", "application.name", "media.name"):
        val = str(props.get(key, "") or "").strip().lower()
        if any(name in val for name in _TTS_STREAM_NAMES):
            return True
    return False


def _parse_volume_pct(vol_obj) -> int | None:
    if isinstance(vol_obj, dict):
        for ch in vol_obj.values():
            if isinstance(ch, dict):
                pct = str(ch.get("value_percent", "") or "")
                m = re.search(r"(\d+)\s*%", pct)
                if m:
                    return int(m.group(1))
    return None


def _list_sink_inputs() -> list[tuple[int, int, dict]]:
    """Return [(index, volume_pct, properties), ...] for active playback streams."""
    if not shutil.which("pactl"):
        return []
    # Prefer JSON output (PipeWire-Pulse / PulseAudio >= 16)
    try:
        res = subprocess.run(
            ["pactl", "--format=json", "list", "sink-inputs"],
            capture_output=True, text=True, timeout=2.0, check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            if isinstance(data, list):
                out = []
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    idx = item.get("index")
                    pct = _parse_volume_pct(item.get("volume"))
                    props = item.get("properties") or {}
                    if idx is not None and pct is not None:
                        out.append((int(idx), int(pct), props))
                return out
    except Exception:
        pass

    # Fallback: plain text `pactl list sink-inputs`
    try:
        res = subprocess.run(
            ["pactl", "list", "sink-inputs"],
            capture_output=True, text=True, timeout=2.0, check=False,
        )
        if res.returncode != 0 or not res.stdout:
            return []
        out = []
        cur_idx: int | None = None
        cur_pct: int | None = None
        cur_props: dict = {}
        for line in res.stdout.splitlines():
            m_id = re.match(r"^Sink Input #(\d+)", line.strip())
            if m_id:
                if cur_idx is not None and cur_pct is not None:
                    out.append((cur_idx, cur_pct, cur_props))
                cur_idx = int(m_id.group(1))
                cur_pct = None
                cur_props = {}
                continue
            if cur_idx is None:
                continue
            if "Volume:" in line and cur_pct is None:
                m_vol = re.search(r"(\d+)%", line)
                if m_vol:
                    cur_pct = int(m_vol.group(1))
            m_prop = re.match(r'^\s*([a-zA-Z0-9._-]+)\s*=\s*"([^"]*)"', line)
            if m_prop:
                cur_props[m_prop.group(1)] = m_prop.group(2)
        if cur_idx is not None and cur_pct is not None:
            out.append((cur_idx, cur_pct, cur_props))
        return out
    except Exception:
        return []


def _set_sink_input_volume(index: int, pct: int) -> None:
    try:
        subprocess.run(
            ["pactl", "set-sink-input-volume", str(int(index)), f"{int(pct)}%"],
            capture_output=True, timeout=2.0, check=False,
        )
    except Exception:
        pass


def restore_ducked() -> None:
    """Restore any streams currently ducked by Crescent (safe to call from stop())."""
    with _DUCK_LOCK:
        items = list(_DUCKED.items())
        _DUCKED.clear()
    for idx, entry in items:
        orig_pct = entry[0] if isinstance(entry, tuple) else int(entry)
        _set_sink_input_volume(idx, orig_pct)


@contextmanager
def duck_audio(volume_pct: int = 30):
    """Temporarily lower non-TTS playback streams to `volume_pct`% of their current level."""
    pct = max(5, min(100, int(volume_pct or 30)))
    if pct >= 100 or not shutil.which("pactl"):
        yield
        return

    acquired: list[int] = []
    try:
        for idx, orig_pct, props in _list_sink_inputs():
            if orig_pct <= 0 or _is_tts_stream(props):
                continue
            target = max(5, min(95, round(orig_pct * pct / 100.0)))
            should_duck = False
            with _DUCK_LOCK:
                if idx in _DUCKED:
                    orig, count = _DUCKED[idx]
                    _DUCKED[idx] = (orig, count + 1)
                    acquired.append(idx)
                elif target < orig_pct:
                    _DUCKED[idx] = (orig_pct, 1)
                    acquired.append(idx)
                    should_duck = True
            if should_duck:
                _set_sink_input_volume(idx, target)
    except Exception:
        pass

    try:
        yield
    finally:
        for idx in acquired:
            restore_to: int | None = None
            with _DUCK_LOCK:
                entry = _DUCKED.get(idx)
                if entry is not None:
                    orig, count = entry
                    if count <= 1:
                        _DUCKED.pop(idx, None)
                        restore_to = orig
                    else:
                        _DUCKED[idx] = (orig, count - 1)
            if restore_to is not None:
                _set_sink_input_volume(idx, restore_to)
