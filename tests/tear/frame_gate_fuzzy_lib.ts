// Shared factory for the FrameGate fuzzy-mode tear tests
// (frame_gate_fuzzy.tear.ts at stable_ticks=1,
//  frame_gate_fuzzy2.tear.ts at stable_ticks=2).
//
// Frame values are uniform signature bytes. The choice values form
// three far-apart groups (10/12, 100/102, 200/202): within a group the
// mean-absolute-difference similarity is >= 0.99 (jitter), across
// groups <= 0.65 (a real change). That makes group identity — not a
// re-implementation of the similarity metric — the oracle state:
// a settled new group must OCR, jitter inside the last OCR'd group
// must not. Same Python bridge as the exact-mode test
// (tests/tear/gate_bridge.ts + frame_gate_host.py).

import { assert, choice, expect, host, test, type Choice } from "@anomaly/tear/mbt";
import { bridge, GateBridge, type Snap } from "./gate_bridge.ts";

const STABILITY_THRESHOLD = 0.98;
const CONSISTENCY_THRESHOLD = 0.97;
const BUG_DOUBLE_OCR = "double-ocr";

type Act =
  | { op: "offer"; frame: number | null }
  | { op: "seed"; frame: number }
  | { op: "reset" };

interface State {
  lastOcrGroup: string | null; // group of the last frame offer() OCR'd, or the seed group
  lastOcrValue: number | null;
  lastValue: number | null; // last non-None offered/seeded frame value
  sinceOcrAllSameGroup: boolean; // every offer since then was in that group (None transparent)
  runGroup: string | null; // current run of same-group offers
  runCount: number;
  fresh: boolean; // no non-None offer since trial start / reset / seed
}

function groupOf(v: number): string {
  return v < 50 ? "a" : v < 150 ? "b" : "c";
}

export function frameGateFuzzyTest(stableTicks: number, id: string) {
  const gate = host<GateBridge, Act, boolean | null, Snap>({
    open: async (ctx) => {
      await bridge.call({
        op: "open",
        stableTicks,
        stabilityThreshold: STABILITY_THRESHOLD,
        consistencyThreshold: CONSISTENCY_THRESHOLD,
        bug: ctx.bug ?? null,
      });
      return bridge;
    },
    act: async (_app, action) => (await bridge.call({ op: "act", action })).reply as boolean | null,
    observe: async () => (await bridge.call({ op: "observe" })).snapshot,
  });

  return test<Act, State, { gate: typeof gate }>({
    id,
    description: `FrameGate fuzzy mode (stable_ticks=${stableTicks}): jitter settles without re-OCR, a settled new group OCRs once`,
    maxSteps: 12,
    bug: BUG_DOUBLE_OCR,
    hosts: { gate },
    state: (): State => ({
      lastOcrGroup: null,
      lastOcrValue: null,
      lastValue: null,
      sinceOcrAllSameGroup: false,
      runGroup: null,
      runCount: 0,
      fresh: true,
    }),
    choices(): Choice<Act>[] {
      return [
        choice<Act>({ op: "offer", frame: 10 }, 3),
        choice<Act>({ op: "offer", frame: 12 }, 2),
        choice<Act>({ op: "offer", frame: 100 }, 3),
        choice<Act>({ op: "offer", frame: 102 }, 2),
        choice<Act>({ op: "offer", frame: 200 }, 1),
        choice<Act>({ op: "offer", frame: 202 }, 1),
        choice<Act>({ op: "offer", frame: null }),
        choice<Act>({ op: "seed", frame: 10 }),
        choice<Act>({ op: "seed", frame: 100 }),
        choice<Act>({ op: "seed", frame: 200 }),
        choice<Act>({ op: "reset" }),
      ];
    },
    act(w, a) {
      if (a.op === "offer") {
        if (a.frame !== null) {
          const g = groupOf(a.frame);
          if (g === w.state.runGroup) w.state.runCount += 1;
          else {
            w.state.runGroup = g;
            w.state.runCount = 1;
          }
          w.state.lastValue = a.frame;
          if (w.state.lastOcrGroup !== null && g !== w.state.lastOcrGroup) {
            w.state.sinceOcrAllSameGroup = false;
          }
        }
      } else if (a.op === "seed") {
        w.state.lastOcrGroup = groupOf(a.frame);
        w.state.lastOcrValue = a.frame;
        w.state.lastValue = a.frame;
        w.state.sinceOcrAllSameGroup = true;
        w.state.runGroup = groupOf(a.frame);
        w.state.runCount = 0;
        w.state.fresh = true;
      } else {
        w.state.lastOcrGroup = null;
        w.state.lastOcrValue = null;
        w.state.lastValue = null;
        w.state.sinceOcrAllSameGroup = false;
        w.state.runGroup = null;
        w.state.runCount = 0;
        w.state.fresh = true;
      }
      w.hosts.gate.send(a);
    },
    reply(w, sent, reply) {
      const a = sent.action as Act;
      if (a.op !== "offer") return;
      const ocr = reply === true;
      assert(a.frame !== null || !ocr, "none-never-ocr", "offer(None) returned true");
      if (a.frame !== null) {
        const g = groupOf(a.frame);
        assert(!w.state.fresh || !ocr, "first-offer-after-reset-or-seed", `offer(${a.frame}) OCR'd on first sighting`);
        assert(!ocr || w.state.runCount >= stableTicks + 1, "ocr-only-after-settle", `offer(${a.frame}) OCR'd after ${w.state.runCount} same-group offer(s)`);
        assert(
          !(ocr && w.state.lastOcrGroup === g && w.state.sinceOcrAllSameGroup),
          "no-repeat-ocr-same-group",
          `offer(${a.frame}) OCR'd again with only same-group jitter since the last OCR`,
        );
        assert(
          ocr || w.state.runCount < stableTicks + 1 || w.state.lastOcrGroup === g,
          "settled-new-group-must-ocr",
          `offer(${a.frame}) settled ${w.state.runCount}x in a new group but never OCR'd`,
        );
        w.state.fresh = false;
        if (ocr) {
          w.state.lastOcrGroup = g;
          w.state.lastOcrValue = a.frame;
          w.state.sinceOcrAllSameGroup = true;
        }
      }
    },
    check(w) {
      expect(w.snapshots.gate.ocr, "snapshot-ocr-is-last-ocr-value").toEqual(w.state.lastOcrValue);
      expect(w.snapshots.gate.last, "snapshot-last-is-last-frame-value").toEqual(w.state.lastValue);
    },
  });
}
