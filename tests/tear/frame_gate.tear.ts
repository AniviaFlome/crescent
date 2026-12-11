// Tear model test (pass 1) for crescent.frame_gate.FrameGate in exact
// (hash) mode: sequences of offer/seed/reset against stable_ticks=2.
//
// Tear has no Python host helper, so this local host spawns the Python
// bridge in frame_gate_host.py (real FrameGate, JSON lines on stdio) and
// forwards every action to it. Invariants assert reply/snapshot facts,
// never a re-implementation of the gate; `state` carries only what the
// app cannot tell us (the last OCR'd frame, the current run length).
//
// Run: nix develop -c npm run test:tear
// (bun + node come from the dev shell; see nix/shell.nix)

import { spawn, type ChildProcess } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { assert, choice, expect, host, test, type Choice } from "@anomaly/tear/mbt";

const STABLE_TICKS = 2;
const BUG_DOUBLE_OCR = "double-ocr";

type Act =
  | { op: "offer"; frame: string | null }
  | { op: "seed"; frame: string }
  | { op: "reset" };

interface Snap {
  last: string | null;
  stable: number;
  ocr: string | null;
}

interface State {
  lastOcr: string | null; // last frame offer() OCR'd, or the seed frame
  sinceOcrAllSame: boolean; // every offer since then was that frame (None is transparent)
  runFrame: string | null; // current run of consecutive identical offers
  runCount: number;
  fresh: boolean; // no non-None offer since trial start / reset / seed
}

// One warm Python bridge per tear process; "open" resets the gate inside
// it, so trials do not pay nix develop startup each time.
class GateBridge {
  private proc: ChildProcess | null = null;
  private buf = "";
  private waiters: ((line: string) => void)[] = [];

  private start(): ChildProcess {
    if (this.proc) return this.proc;
    const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
    const proc = spawn(
      "nix",
      ["develop", "-c", ".venv/bin/python", join(root, "tests/tear/frame_gate_host.py")],
      { cwd: root, stdio: ["pipe", "pipe", "inherit"] },
    );
    proc.stdout!.on("data", (chunk: Buffer) => {
      this.buf += chunk.toString();
      let i: number;
      while ((i = this.buf.indexOf("\n")) >= 0) {
        const line = this.buf.slice(0, i);
        this.buf = this.buf.slice(i + 1);
        this.waiters.shift()?.(line);
      }
    });
    proc.on("exit", () => {
      this.proc = null;
    });
    this.proc = proc;
    return proc;
  }

  async call(req: unknown): Promise<{ reply: unknown; snapshot: Snap }> {
    const proc = this.start();
    const lineP = new Promise<string>((resolve) => this.waiters.push(resolve));
    proc.stdin!.write(JSON.stringify(req) + "\n");
    const out = JSON.parse(await lineP) as { ok: boolean; reply: unknown; snapshot: Snap; error?: string };
    if (!out.ok) throw new Error(`frame_gate_host: ${out.error ?? "unknown error"}`);
    return out;
  }
}

const bridge = new GateBridge();

const gate = host<GateBridge, Act, boolean | null, Snap>({
  open: async (ctx) => {
    await bridge.call({ op: "open", stableTicks: STABLE_TICKS, bug: ctx.bug ?? null });
    return bridge;
  },
  act: async (_app, action) => (await bridge.call({ op: "act", action })).reply as boolean | null,
  observe: async () => (await bridge.call({ op: "observe" })).snapshot,
});

export default test<Act, State, { gate: typeof gate }>({
  id: "frame-gate-exact",
  description: "FrameGate exact mode: settled frames OCR once, None/reset/seed behave",
  maxSteps: 12,
  bug: BUG_DOUBLE_OCR,
  hosts: { gate },
  state: (): State => ({
    lastOcr: null,
    sinceOcrAllSame: false,
    runFrame: null,
    runCount: 0,
    fresh: true,
  }),
  choices(): Choice<Act>[] {
    return [
      choice<Act>({ op: "offer", frame: "a" }, 3),
      choice<Act>({ op: "offer", frame: "b" }, 3),
      choice<Act>({ op: "offer", frame: "c" }, 1),
      choice<Act>({ op: "offer", frame: null }),
      choice<Act>({ op: "seed", frame: "a" }),
      choice<Act>({ op: "seed", frame: "b" }),
      choice<Act>({ op: "reset" }),
    ];
  },
  act(w, a) {
    if (a.op === "offer") {
      if (a.frame !== null) {
        if (a.frame === w.state.runFrame) w.state.runCount += 1;
        else {
          w.state.runFrame = a.frame;
          w.state.runCount = 1;
        }
        if (w.state.lastOcr !== null && a.frame !== w.state.lastOcr) {
          w.state.sinceOcrAllSame = false;
        }
      }
    } else if (a.op === "seed") {
      w.state.lastOcr = a.frame;
      w.state.sinceOcrAllSame = true;
      w.state.runFrame = a.frame;
      w.state.runCount = 0;
      w.state.fresh = true;
    } else {
      w.state.lastOcr = null;
      w.state.sinceOcrAllSame = false;
      w.state.runFrame = null;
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
      assert(!w.state.fresh || !ocr, "first-offer-after-reset-or-seed", `offer(${a.frame}) OCR'd on first sighting`);
      assert(!ocr || w.state.runCount >= STABLE_TICKS + 1, "ocr-only-after-settle", `offer(${a.frame}) OCR'd after ${w.state.runCount} identical offer(s)`);
      assert(
        !(ocr && w.state.lastOcr === a.frame && w.state.sinceOcrAllSame),
        "no-repeat-ocr-same-frame",
        `offer(${a.frame}) OCR'd again with no other frame OCR'd since`,
      );
      assert(
        ocr || w.state.runCount < STABLE_TICKS + 1 || w.state.lastOcr === a.frame,
        "settled-new-frame-must-ocr",
        `offer(${a.frame}) settled ${w.state.runCount}x but never OCR'd`,
      );
      w.state.fresh = false;
      if (ocr) {
        w.state.lastOcr = a.frame;
        w.state.sinceOcrAllSame = true;
      }
    }
  },
  check(w) {
    expect(w.snapshots.gate.ocr, "snapshot-ocr-is-last-ocr-frame").toEqual(w.state.lastOcr);
    expect(w.snapshots.gate.last, "snapshot-last-is-current-run-frame").toEqual(w.state.runFrame);
  },
});
