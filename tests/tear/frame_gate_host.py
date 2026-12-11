"""Tear host bridge for FrameGate (tests/tear/frame_gate.tear.ts).

Tear has no Python host helper, so the TypeScript local host in the
``*.tear.ts`` file spawns this process and forwards actions to it over
JSON lines on stdin/stdout. This shim only translates transport: every
decision is made by the real ``crescent.frame_gate.FrameGate``.

Requests (one JSON object per line):
  {"op": "open", "stableTicks": 2, "bug": null}
  {"op": "act", "action": {"op": "offer", "frame": "a" | null}}
  {"op": "act", "action": {"op": "seed", "frame": "a"}}
  {"op": "act", "action": {"op": "reset"}}
  {"op": "observe"}

Every reply is one JSON line: {"ok": true, "reply": <bool|null>,
"snapshot": {"last": ..., "stable": int, "ocr": ...}}.
"""
from __future__ import annotations

import json
import sys

from crescent import frame_gate
from crescent.frame_gate import FrameGate

BUG_DOUBLE_OCR = "double-ocr"

_ORIGINAL_CHANGE_SIMILARITY = frame_gate.change_similarity


def _zero_change_similarity(_a: object, _b: object) -> float:
    return 0.0


def _snapshot(gate: FrameGate) -> dict[str, object]:
    return {
        "last": gate._last,
        "stable": gate._stable,
        "ocr": gate._ocr,
    }


def _serve() -> None:
    gate: FrameGate | None = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            op = req.get("op")
            if op == "open":
                bug = req.get("bug")
                # Planted bug (--plant-bug): the consistency check in
                # FrameGate.offer compares against change_similarity();
                # pinning it to 0.0 disables that guard in the real code
                # path, so a settled frame re-OCRs every tick. Restore the
                # original on non-bug opens: this process stays warm
                # across trials.
                frame_gate.change_similarity = (
                    _zero_change_similarity
                    if bug == BUG_DOUBLE_OCR
                    else _ORIGINAL_CHANGE_SIMILARITY
                )
                gate = FrameGate(stable_ticks=int(req.get("stableTicks", 2)))
                reply: bool | None = None
            elif op == "act":
                if gate is None:
                    raise RuntimeError("act before open")
                action = req["action"]
                kind = action["op"]
                if kind == "offer":
                    reply = gate.offer(action.get("frame"))
                elif kind == "seed":
                    gate.seed(action.get("frame"))
                    reply = None
                elif kind == "reset":
                    gate.reset()
                    reply = None
                else:
                    raise ValueError(f"unknown action op: {kind!r}")
            elif op == "observe":
                reply = None
            else:
                raise ValueError(f"unknown op: {op!r}")
            out = {
                "ok": True,
                "reply": reply,
                "snapshot": _snapshot(gate) if gate is not None else None,
            }
        except Exception as exc:  # keep the bridge alive; surface as reply
            out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    _serve()
