// Tear model test (pass 2) for Crescent's Qt Widgets UiShell + FloatingReaderWindow.
//
// Drives the real UiShell, FloatingReaderWindow, ControlWindow, and AppController
// (with a fake overlay sink) through seeded sequences of user interactions:
// expand/compact, source-text toggle, toolbar lock/auto-hide, hover, opacity &
// transparent background, input mode cycle, inline edit, settings draft dirty
// state, translation delivery, GTK overlay toggle, minimize, and activate.
//
// Run: nix develop -c tear test tests/tear/ui_shell.tear.ts --runs 300

import { spawn, type ChildProcess } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { assert, choice, expect, host, test, type Choice } from "@anomaly/tear/mbt";

const BUG_DUPLICATE_OVERLAY = "duplicate-overlay";

type Act =
  | { op: "expand"; page: number }
  | { op: "compact" }
  | { op: "toggle_source" }
  | { op: "toggle_lock" }
  | { op: "toggle_transparent" }
  | { op: "set_opacity"; value: number }
  | { op: "cycle_mode" }
  | { op: "inline_edit"; text: string }
  | { op: "edit_setting"; key: string; value: number }
  | { op: "discard_settings" }
  | { op: "save_settings" }
  | { op: "hover_enter" }
  | { op: "hover_leave" }
  | { op: "deliver_translation"; src: string; dst: string }
  | { op: "toggle_overlay" }
  | { op: "minimize" }
  | { op: "activate" };

interface Snap {
  readerVisible: boolean;
  controlVisible: boolean;
  currentPage: number;
  compactActive: boolean;
  inputMode: string;
  overlayVisible: boolean;
  overlaySuppressed: boolean;
  overlayUserForced: boolean;
  overlayMode: string;
  hasTranslation: boolean;
  liveShowSource: boolean;
  readerToggleSourceChecked: boolean;
  readerSourceVisible: boolean;
  readerToolbarLocked: boolean;
  readerLockChecked: boolean;
  readerBgTransparent: boolean;
  readerOpacity: number;
  readerHasShadow: boolean;
  toolbarVisible: boolean;
  hovered: boolean;
  settingsDirty: boolean;
  settingsNavHasDot: boolean;
  readerIsDialog: boolean;
  readerWindowTitle: string;
}

class UiShellBridge {
  private proc: ChildProcess | null = null;
  private buf = "";
  private waiters: ((line: string) => void)[] = [];

  private start(): ChildProcess {
    if (this.proc) return this.proc;
    const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
    const proc = spawn(
      join(root, ".venv/bin/python"),
      [join(root, "tests/tear/ui_shell_host.py")],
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
    const out = JSON.parse(await lineP) as {
      ok: boolean;
      reply: unknown;
      snapshot: Snap;
      error?: string;
    };
    if (!out.ok) throw new Error(`ui_shell_host: ${out.error ?? "unknown error"}`);
    return out;
  }
}

const bridge = new UiShellBridge();

const uiShell = host<UiShellBridge, Act, unknown, Snap>({
  open: async (ctx) => {
    await bridge.call({ op: "open", bug: ctx.bug ?? null });
    return bridge;
  },
  act: async (_app, action) => (await bridge.call({ op: "act", action })).reply,
  observe: async () => (await bridge.call({ op: "observe" })).snapshot,
});

interface State {
  lastOp: string;
  expandedPage: number | null;
}

export default test<Act, State, { ui: typeof uiShell }>({
  id: "ui-shell-state",
  description: "FloatingReaderWindow & ControlWindow stay consistent across toggles, drafts, and swaps",
  maxSteps: 20,
  bug: BUG_DUPLICATE_OVERLAY,
  hosts: { ui: uiShell },
  state: (): State => ({ lastOp: "open", expandedPage: null }),
  choices(w): Choice<Act>[] {
    const snap = w.snapshots.ui;
    const items: Choice<Act>[] = [
      choice<Act>({ op: "deliver_translation", src: "こんにちは", dst: "Hello" }, 2),
      choice<Act>({ op: "toggle_overlay" }, 1),
      choice<Act>({ op: "minimize" }, 1),
      choice<Act>({ op: "activate" }, 1),
      choice<Act>({ op: "edit_setting", key: "history_limit", value: 250 }, 1),
      choice<Act>({ op: "discard_settings" }, 1),
      choice<Act>({ op: "save_settings" }, 1),
    ];
    if (snap.readerVisible) {
      items.push(
        choice<Act>({ op: "expand", page: 0 }, 1),
        choice<Act>({ op: "expand", page: 2 }, 2),
        choice<Act>({ op: "expand", page: 3 }, 1),
        choice<Act>({ op: "toggle_source" }, 2),
        choice<Act>({ op: "toggle_lock" }, 2),
        choice<Act>({ op: "toggle_transparent" }, 1),
        choice<Act>({ op: "set_opacity", value: 0.2 }, 1),
        choice<Act>({ op: "set_opacity", value: 0.88 }, 1),
        choice<Act>({ op: "cycle_mode" }, 1),
        choice<Act>({ op: "inline_edit", text: "Edited line" }, 1),
        choice<Act>({ op: "hover_enter" }, 1),
        choice<Act>({ op: "hover_leave" }, 2),
      );
    }
    if (snap.controlVisible) {
      items.push(
        choice<Act>({ op: "compact" }, 3),
        choice<Act>({ op: "expand", page: 1 }, 1),
        choice<Act>({ op: "expand", page: 4 }, 1),
      );
    }
    return items;
  },
  act(w, a) {
    w.state.lastOp = a.op;
    w.state.expandedPage = a.op === "expand" ? a.page : null;
    w.hosts.ui.send(a);
  },
  check(w) {
    const s = w.snapshots.ui;
    assert(!(s.readerVisible && s.controlVisible), "mutually-exclusive-windows", "both reader and control visible");
    assert(s.readerIsDialog && s.readerWindowTitle === "Crescent Reader", "reader-wm-floating-hint", "missing Dialog flag or title");
    assert(
      !(s.readerVisible && !s.overlayUserForced && s.overlayVisible),
      "no-duplicate-overlay",
      "GTK overlay shown automatically while Floating Reader is visible",
    );
    assert(["ocr", "hook", "clipboard"].includes(s.inputMode), "input-mode-valid", `invalid input mode: ${s.inputMode}`);
    expect(s.readerToggleSourceChecked, "source-toggle-matches-config").toEqual(s.liveShowSource);
    expect(s.readerSourceVisible, "source-label-visibility").toEqual(s.liveShowSource && s.hasTranslation);
    expect(s.readerLockChecked, "lock-toggle-matches-config").toEqual(s.readerToolbarLocked);
    expect(s.readerHasShadow, "transparent-shadow-sync").toEqual(
      s.readerBgTransparent || s.readerOpacity < 0.45,
    );
    expect(s.settingsNavHasDot, "dirty-sidebar-indicator").toEqual(s.settingsDirty);
    if (s.readerVisible && s.readerToolbarLocked) {
      assert(s.toolbarVisible, "locked-toolbar-stays-visible", "toolbar hidden while locked");
    }
    if (w.state.lastOp === "toggle_source") {
      expect(s.overlayMode, "overlay-mode-sync").toEqual(s.liveShowSource ? "bilingual" : "translation");
    }
    if (w.state.lastOp === "activate" && s.compactActive && !s.overlayUserForced) {
      assert(s.overlaySuppressed && !s.overlayVisible, "overlay-cleared-on-reader-restore", "reader restored without suppressing overlay");
    }
    if (w.state.lastOp === "compact") {
      assert(s.readerVisible && !s.controlVisible, "compact-shows-reader", "compact did not return to floating reader");
      assert(s.toolbarVisible, "compact-shows-toolbar", "toolbar hidden right after returning to reader");
    }
    if (w.state.lastOp === "expand" && w.state.expandedPage !== null) {
      assert(
        s.controlVisible && !s.readerVisible && s.currentPage === w.state.expandedPage,
        "expand-shows-control",
        `expand(${w.state.expandedPage}) mismatch`,
      );
    }
    if (
      w.state.lastOp === "hover_leave" &&
      s.readerVisible &&
      !s.readerToolbarLocked &&
      !s.hovered
    ) {
      assert(!s.toolbarVisible, "unlocked-unhovered-toolbar-hides", "toolbar stayed visible after hover_leave");
    }
  },
});
