#!/usr/bin/env python3
"""Tear v4 model-based test host for crescent.frame_gate.FrameGate.

Run with:
    nix develop -c tear test --host '.venv/bin/python tests/tear_frame_gate.py' --runs 500
    nix develop -c tear test --host '.venv/bin/python tests/tear_frame_gate.py' --runs 200 --plant-bug
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

import numpy as np

from crescent.frame_gate import FrameGate, change_similarity, frame_similarity


FRAMES = ("A", "B", "C")
STABLE_TICKS = 2


def _build_fuzzy_scenes() -> dict[str, np.ndarray]:
    """Deterministic 48x48 grayscale scenes exercising MSSIM & localized change."""
    y, x = np.mgrid[0:48, 0:48]
    # Dark dialogue box with a subtle horizontal gradient
    base = np.full((48, 48), 24.0, dtype=np.float64) + (x * 0.5)
    # Scene A: text band in top-left
    scene_a = base.copy()
    scene_a[8:16, 8:32] = 220.0
    # Scene A + tiny 1-level uniform jitter (should NOT retrigger OCR)
    scene_a_jitter = np.clip(scene_a + ((x + y) % 2) * 1.0, 0.0, 255.0)
    # Scene A with a localized line change in a 16x16 patch (bottom-left)
    scene_a_line2 = scene_a.copy()
    scene_a_line2[24:40, 8:24] = 235.0
    # Scene B: bright inverted layout
    scene_b = 240.0 - base
    scene_b[16:32, 16:40] = 20.0
    return {
        "sceneA": scene_a,
        "sceneA_jitter": scene_a_jitter,
        "sceneA_line2": scene_a_line2,
        "sceneB": scene_b,
    }


FUZZY_SCENES = _build_fuzzy_scenes()
FUZZY_NAMES = ("sceneA", "sceneA_jitter", "sceneA_line2", "sceneB")


class _BuggyFrameGate(FrameGate):
    """Planted-bug variant: skips the duplicate-OCR consistency check."""

    def offer(self, frame) -> bool:
        if frame is None:
            return False
        if self._last is None:
            self._last = frame
            self._stable = 0
            return False
        if self._similarity(self._last, frame) >= self.stability_threshold:
            self._stable += 1
            self._last = frame
        else:
            self._last = frame
            self._stable = 0
            return False
        if self._stable < self.stable_ticks:
            return False
        # BUG: forgot to check self._ocr consistency
        self._ocr = frame
        return True


class _BuggyFuzzyGate(FrameGate):
    """Planted-bug variant: mutates _stable on None frames."""

    def offer(self, frame) -> bool:
        if frame is None:
            self._stable = 0
            return False
        return super().offer(frame)


class FrameGateSession:
    def __init__(self, bug: str | None = None):
        cls = _BuggyFrameGate if bug == "skip-consistency" else FrameGate
        self.gate = cls(
            stable_ticks=STABLE_TICKS,
            stability_threshold=1.0,
            consistency_threshold=1.0,
        )
        self.last_frame: str | None = None
        self.consecutive_same: int = 0
        self.last_ocr: str | None = None
        self.last_action: dict | None = None
        self.last_reply: bool | None = None

    def choices(self) -> list[dict]:
        out: list[dict] = []
        for f in FRAMES:
            out.append({"weight": 3, "action": {"op": "offer", "frame": f}})
        for f in FRAMES:
            out.append({"weight": 1, "action": {"op": "seed", "frame": f}})
        out.append({"weight": 1, "action": {"op": "reset"}})
        return out

    def act(self, action: dict) -> dict:
        op = action["op"]
        self.last_action = action
        if op == "offer":
            f = action["frame"]
            if self.last_frame == f:
                self.consecutive_same += 1
            else:
                self.last_frame = f
                self.consecutive_same = 0
            fired = self.gate.offer(f)
            self.last_reply = fired
            return {"fired": fired}
        if op == "seed":
            f = action["frame"]
            self.gate.seed(f)
            self.last_frame = f
            self.consecutive_same = STABLE_TICKS
            self.last_ocr = f
            self.last_reply = None
            return {"seeded": f}
        if op == "reset":
            self.gate.reset()
            self.last_frame = None
            self.consecutive_same = 0
            self.last_ocr = None
            self.last_reply = None
            return {"reset": True}
        raise ValueError(f"unknown op: {op}")

    def check(self) -> dict | None:
        if self.last_action and self.last_action["op"] == "offer" and self.last_reply:
            f = self.last_action["frame"]
            if self.consecutive_same < STABLE_TICKS:
                return {
                    "name": "requires-stability",
                    "message": (
                        f"offer({f!r}) fired after only {self.consecutive_same} "
                        f"consecutive identical frames (need {STABLE_TICKS})"
                    ),
                    "expected": STABLE_TICKS,
                    "observed": self.consecutive_same,
                }
            if self.last_ocr == f:
                return {
                    "name": "no-duplicate-ocr",
                    "message": f"offer({f!r}) fired again for already-OCR'd frame {f!r}",
                    "expected": False,
                    "observed": True,
                }
            self.last_ocr = f
        return None

    def snapshot(self) -> dict:
        return {
            "last": self.gate._last,
            "stable": self.gate._stable,
            "ocr": self.gate._ocr,
        }

    def state_json(self) -> dict:
        return {
            "last_frame": self.last_frame,
            "consecutive_same": self.consecutive_same,
            "last_ocr": self.last_ocr,
        }


class FuzzyFrameGateSession:
    """Pass 2: fuzzy MSSIM mode (Luna thresholds 0.5 / 0.95) + None frames."""

    def __init__(self, bug: str | None = None):
        cls = _BuggyFuzzyGate if bug == "none-resets-stable" else FrameGate
        self.gate = cls(
            stable_ticks=STABLE_TICKS,
            stability_threshold=0.5,
            consistency_threshold=0.95,
        )
        self.last_action: dict | None = None
        self.last_reply: bool | None = None
        self.pre_snap: dict | None = None
        self.last_ocr_name: str | None = None
        self.same_run_name: str | None = None
        self.same_run_len: int = 0

    def _scene_name(self, arr) -> str | None:
        if arr is None:
            return None
        for name, ref in FUZZY_SCENES.items():
            if arr is ref:
                return name
        return "unknown"

    def snapshot(self) -> dict:
        return {
            "last": self._scene_name(self.gate._last),
            "stable": self.gate._stable,
            "ocr": self._scene_name(self.gate._ocr),
        }

    def state_json(self) -> dict:
        return {
            "last_ocr_name": self.last_ocr_name,
            "same_run_name": self.same_run_name,
            "same_run_len": self.same_run_len,
        }

    def choices(self) -> list[dict]:
        out: list[dict] = []
        for name in FUZZY_NAMES:
            out.append({"weight": 3, "action": {"op": "offer", "scene": name}})
        out.append({"weight": 2, "action": {"op": "offer", "scene": None}})
        for name in ("sceneA", "sceneB"):
            out.append({"weight": 1, "action": {"op": "seed", "scene": name}})
        out.append({"weight": 1, "action": {"op": "seed", "scene": None}})
        out.append({"weight": 1, "action": {"op": "reset"}})
        return out

    def act(self, action: dict) -> dict:
        op = action["op"]
        self.last_action = action
        self.pre_snap = self.snapshot()
        if op == "offer":
            name = action["scene"]
            arr = FUZZY_SCENES[name] if name is not None else None
            fired = self.gate.offer(arr)
            self.last_reply = fired
            if name is not None:
                if self.same_run_name == name:
                    self.same_run_len += 1
                else:
                    self.same_run_name = name
                    self.same_run_len = 1
            return {"fired": fired}
        if op == "seed":
            name = action["scene"]
            arr = FUZZY_SCENES[name] if name is not None else None
            self.gate.seed(arr)
            self.last_reply = None
            if name is not None:
                self.last_ocr_name = name
                self.same_run_name = name
                self.same_run_len = STABLE_TICKS + 1
            return {"seeded": name}
        if op == "reset":
            self.gate.reset()
            self.last_reply = None
            self.last_ocr_name = None
            self.same_run_name = None
            self.same_run_len = 0
            return {"reset": True}
        raise ValueError(f"unknown op: {op}")

    def check(self) -> dict | None:
        if self.last_action is None or self.pre_snap is None:
            return None
        op = self.last_action["op"]
        post_snap = self.snapshot()

        # Invariant 1: None frames are strictly a no-op for offer and seed.
        if op in ("offer", "seed") and self.last_action["scene"] is None:
            if self.last_reply:
                return {
                    "name": "none-never-fires",
                    "message": "offer(None) returned True",
                    "expected": False,
                    "observed": True,
                }
            if post_snap != self.pre_snap:
                return {
                    "name": "none-is-noop",
                    "message": f"{op}(None) mutated gate state",
                    "expected": self.pre_snap,
                    "observed": post_snap,
                }
            return None

        if op == "offer":
            name = self.last_action["scene"]
            arr = FUZZY_SCENES[name]
            # Invariant 2: jitter on sceneA must never re-trigger OCR.
            if self.last_reply and self.last_ocr_name in ("sceneA", "sceneA_jitter") and name in ("sceneA", "sceneA_jitter"):
                return {
                    "name": "no-jitter-retrigger",
                    "message": f"offer({name!r}) re-triggered OCR after {self.last_ocr_name!r}",
                    "expected": False,
                    "observed": True,
                }
            # Invariant 3: if a genuinely changed scene is offered stable_ticks+1
            # consecutive times, it must have fired on or before that step.
            if (
                self.same_run_len == STABLE_TICKS + 1
                and self.last_ocr_name is not None
                and change_similarity(FUZZY_SCENES[self.last_ocr_name], arr) < 0.95
                and not self.last_reply
            ):
                return {
                    "name": "settled-change-fires",
                    "message": (
                        f"offer({name!r}) did not fire after {self.same_run_len} "
                        f"consecutive identical frames (last_ocr={self.last_ocr_name!r})"
                    ),
                    "expected": True,
                    "observed": False,
                }
            if self.last_reply:
                self.last_ocr_name = name
        return None


def _open_channels():
    fds = os.environ.pop("TEAR_CHANNEL_FDS", None)
    if fds:
        r_fd, w_fd = (int(x) for x in fds.split(",", 1))
        return os.fdopen(r_fd, "r", encoding="utf-8", buffering=1), os.fdopen(
            w_fd, "w", encoding="utf-8", buffering=1
        )
    return sys.stdin, sys.stdout


def _base_reply(req_id: int, session) -> dict:
    reply: dict = {
        "v": 4,
        "id": req_id,
        "ok": True,
        "idle": True,
        "out": [],
        "nextTimerNs": None,
        "timers": {"gate": None} if session is not None else {},
        "events": [],
        "done": [],
        "decisions": {
            "platform": {"decisions": []},
            "runtime": {"decisions": []},
        },
        "nodes": [],
        "commands": [],
    }
    if session is not None:
        reply["state"] = session.state_json()
    return reply


def main() -> int:
    reader, writer = _open_channels()
    session = None

    for raw in reader:
        line = raw.strip()
        if not line:
            continue
        req = json.loads(line)
        req_id = req["id"]
        op = req["op"]
        reply = _base_reply(req_id, session)

        if op == "describe":
            reply["result"] = {
                "tests": [
                    {
                        "id": "frame-gate",
                        "description": "FrameGate exact mode: stability and duplicate-OCR invariants",
                        "maxSteps": 12,
                        "bug": "skip-consistency",
                        "hosts": ["gate"],
                    },
                    {
                        "id": "frame-gate-fuzzy",
                        "description": "FrameGate fuzzy MSSIM mode: None no-op, jitter immunity, localized change liveness",
                        "maxSteps": 24,
                        "bug": "none-resets-stable",
                        "hosts": ["gate"],
                    },
                ]
            }
        elif op == "open":
            test_id = req.get("test", "frame-gate")
            if test_id == "frame-gate-fuzzy":
                session = FuzzyFrameGateSession(bug=req.get("bug"))
            else:
                session = FrameGateSession(bug=req.get("bug"))
            reply["timers"] = {"gate": None}
            reply["state"] = session.state_json()
        elif op == "choices":
            assert session is not None
            reply["result"] = {"choices": session.choices()}
        elif op == "act":
            assert session is not None
            reply["result"] = session.act(req["action"])
            reply["state"] = session.state_json()
        elif op in ("reply", "turn"):
            assert session is not None
        elif op == "check":
            assert session is not None
            failure = session.check()
            reply["state"] = session.state_json()
            if failure is not None:
                reply["ok"] = False
                reply["error"] = {
                    "kind": "assert",
                    "message": failure["message"],
                    "failure": failure,
                }
        elif op == "settle":
            assert session is not None
            reply["result"] = session.snapshot()
        elif op == "close":
            session = None
            reply["timers"] = {}
            reply.pop("state", None)
        else:
            reply["ok"] = False
            reply["error"] = {
                "kind": "protocol",
                "message": f"unsupported op: {op}",
            }

        writer.write(json.dumps(reply, separators=(",", ":")) + "\n")
        writer.flush()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
