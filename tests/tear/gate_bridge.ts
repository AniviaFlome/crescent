// Shared Python bridge client for the FrameGate tear tests.
//
// Tear has no Python host helper, so each test's local host spawns the
// Python shim in frame_gate_host.py (real FrameGate, JSON lines on
// stdio) and forwards every action to it. One warm bridge per tear
// process; the shim's "open" resets/recreates the gate, so trials do
// not pay nix develop startup each time.

import { spawn, type ChildProcess } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export interface Snap {
  last: string | number | null;
  stable: number;
  ocr: string | number | null;
}

export class GateBridge {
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

export const bridge = new GateBridge();
