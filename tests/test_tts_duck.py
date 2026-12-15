"""Tests for PipeWire/PulseAudio TTS audio ducking."""
from __future__ import annotations

import json
import subprocess

import pytest

from crescent.tts import duck


def test_duck_audio_lowers_and_restores_non_tts_streams(monkeypatch):
    calls: list[list[str]] = []
    fake_streams = [
        {
            "index": 42,
            "volume": {"front-left": {"value_percent": "80%"}},
            "properties": {"application.name": "Cyberpunk 2077", "application.process.binary": "wine64-preloader"},
        },
        {
            "index": 99,
            "volume": {"front-left": {"value_percent": "100%"}},
            "properties": {"application.name": "espeak-ng", "application.process.binary": "espeak-ng"},
        },
    ]

    monkeypatch.setattr(duck.shutil, "which", lambda name: "/usr/bin/pactl" if name == "pactl" else None)

    def fake_run(cmd, **_kwargs):
        calls.append(list(cmd))
        if cmd[:3] == ["pactl", "--format=json", "list"]:
            return subprocess.CompletedProcess(cmd, 0, json.dumps(fake_streams), "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(duck.subprocess, "run", fake_run)

    with duck.duck_audio(30):
        # Game stream #42 should be ducked to 24% (30% of 80%), TTS stream #99 untouched
        assert ["pactl", "set-sink-input-volume", "42", "24%"] in calls
        assert not any("99" in c for c in calls if "set-sink-input-volume" in c)

    # Restored to exact original 80% on exit
    assert calls[-1] == ["pactl", "set-sink-input-volume", "42", "80%"]


def test_tts_stream_matching_includes_edge_and_playback_tools():
    assert duck._is_tts_stream({"application.name": "edge-tts"})
    assert duck._is_tts_stream({"application.process.binary": "pw-play"})
    assert duck._is_tts_stream({"application.process.binary": "ffplay"})
    assert not duck._is_tts_stream({
        "application.name": "Music Player",
        "application.process.binary": "mpv",
    })


def test_duck_audio_restores_on_exception(monkeypatch):
    calls: list[list[str]] = []
    fake_streams = [
        {
            "index": 7,
            "volume": {"front-left": {"value_percent": "100%"}},
            "properties": {"application.name": "Game"},
        }
    ]
    monkeypatch.setattr(duck.shutil, "which", lambda name: "/usr/bin/pactl" if name == "pactl" else None)

    def fake_run(cmd, **_kwargs):
        calls.append(list(cmd))
        if cmd[:3] == ["pactl", "--format=json", "list"]:
            return subprocess.CompletedProcess(cmd, 0, json.dumps(fake_streams), "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(duck.subprocess, "run", fake_run)

    with pytest.raises(RuntimeError), duck.duck_audio(25):
        raise RuntimeError("boom")

    assert calls[-1] == ["pactl", "set-sink-input-volume", "7", "100%"]
