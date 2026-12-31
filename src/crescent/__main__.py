"""CLI entry."""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if "--launch-hook" in raw_argv:
        idx = raw_argv.index("--launch-hook")
        cmd = raw_argv[idx + 1:]
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        return _launch_hook(cmd)

    ap = argparse.ArgumentParser(prog="crescent", description="Linux LunaTranslator alternative")
    ap.add_argument("--help-engines", action="store_true", help="list OCR/translator availability")
    ap.add_argument("--hook-list", action="store_true", help="list attachable Proton and native processes")
    ap.add_argument("--hook-attach", metavar="TARGET", help="headless CLI texthooker for PID or process name")
    ap.add_argument("--hook-backend", default="auto", help="hook backend: auto|lunahook|textractor|frida|ldpreload|cdp|procmem")
    ap.add_argument("--hook-code", action="append", default=[], help="H/R/E hook code to insert, repeatable")
    ap.add_argument("--hook-json", action="store_true", help="emit JSON lines in --hook-attach mode")
    ap.add_argument("--launch-hook", nargs=argparse.REMAINDER, help="launch a native game with LD_PRELOAD hook; e.g. Steam: crescent --launch-hook %%command%%")
    ap.add_argument("--hook-scan", metavar="PID", help="one-shot procmem UTF-16LE scan of a process, no injection")
    ap.add_argument("--ocr-once", action="store_true", help="one-shot OCR and translate; triggers running GUI if open, else headless")
    ap.add_argument("--trigger", action="store_true", help="trigger capture and settle on running Crescent GUI for compositor keybinds")
    ap.add_argument("--toggle-pause", action="store_true", help="pause or resume the running Crescent GUI")
    ap.add_argument("--toggle-overlay", action="store_true", help="show or hide the running Crescent overlay")
    ap.add_argument("--headless", action="store_true", help="with --ocr-once/--trigger, force standalone headless pass even if GUI is running")
    ap.add_argument("--ui-smoke", action="store_true", help="load the QML UI offscreen and exit for CI")
    ap.add_argument("--engine-stdio", action="store_true",
                    help="run the translation engine as a JSON-lines protocol on stdin/stdout")
    ap.add_argument("--ui-shot", metavar="PATH", help=argparse.SUPPRESS)
    ap.add_argument("--ui-dump", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--ui-page", type=int, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--ui-settings-page", type=int, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--version", action="store_true")
    args = ap.parse_args(argv)

    if args.version:
        from . import __version__
        print(__version__)
        return 0
    if args.help_engines:
        return _engines()
    if args.hook_list:
        return _hook_list()
    if args.hook_attach:
        return _hook_attach(
            args.hook_attach,
            backend=args.hook_backend,
            codes=list(args.hook_code or []),
            as_json=bool(args.hook_json),
        )
    if args.hook_scan:
        return _hook_scan(args.hook_scan)
    if args.toggle_pause:
        return _ipc_only("toggle-pause")
    if args.toggle_overlay:
        return _ipc_only("toggle-overlay")
    if args.trigger:
        if not args.headless:
            from .ipc import send_command
            ok, _detail = send_command("trigger")
            if ok:
                return 0
        return _ocr_once()
    if args.ocr_once:
        if not args.headless:
            from .ipc import send_command
            ok, _detail = send_command("ocr-once")
            if ok:
                return 0
        return _ocr_once()
    if args.ui_smoke:
        from .ui.app import run_app
        return run_app(headless=True)
    if args.engine_stdio:
        from .ui.engine_stdio import run_engine
        return run_engine()
    if args.ui_shot:
        from .ui.app import run_app
        return run_app(headless=True, screenshot_path=args.ui_shot,
                       page=args.ui_page, settings_page=args.ui_settings_page)
    if args.ui_dump:
        from .ui.app import run_app
        return run_app(headless=True, dump=True, page=args.ui_page,
                       settings_page=args.ui_settings_page)
    try:
        from .ui.app import run_app
        return run_app()
    except ImportError as e:
        print(f"GUI deps missing (need nix develop): {e}", file=sys.stderr)
        print("Run tests instead: python -m pytest tests/ -q", file=sys.stderr)
        return 2


def _hook_list() -> int:
    from .hook.wine_env import list_processes
    try:
        procs = list_processes()[:60]
        for p in procs:
            eng = p.engine_hint or "-"
            pfx = p.wine_prefix or "-"
            print(f"{p.pid}\t{p.kind}\t{eng}\t{p.name}\t{pfx}")
    except Exception as e:
        print(f"hook list failed: {e}", file=sys.stderr)
        return 1
    return 0


def _hook_attach(target: str, *, backend: str = "auto", codes: list[str] | None = None,
                 as_json: bool = False) -> int:
    import json
    import time

    from .config import AppConfig
    from .hook.manager import HookManager

    cfg = AppConfig.load()
    arg: int | str = int(target) if str(target).strip().isdigit() else str(target).strip()
    be = HookManager.select_backend(arg, backend_name=backend, cfg=cfg)
    mgr = HookManager(backend=be, flush_ms=cfg.hook_flush_ms)

    def _on_line(thread, text: str) -> None:
        if as_json:
            print(json.dumps({
                "thread_id": thread.thread_id,
                "name": thread.name,
                "hook_code": thread.hook_code,
                "text": text,
            }, ensure_ascii=False), flush=True)
        else:
            print(f"[{thread.name}:{thread.thread_id}] {text}", flush=True)

    mgr.set_callbacks(on_line=_on_line)
    try:
        st = mgr.start(arg)
        print(f"attached: {st.process} (pid={st.pid}, backend={st.backend or be.name})", file=sys.stderr)
        if codes:
            mgr.apply_hook_codes(codes)
        while True:
            poll_fn = getattr(be, "poll", None)
            if callable(poll_fn):
                poll_fn()
            time.sleep(0.25)
    except KeyboardInterrupt:
        return 0
    except Exception as e:
        print(f"hook attach failed: {e}", file=sys.stderr)
        return 1
    finally:
        mgr.stop()


def _launch_hook(cmd: list[str]) -> int:
    if not cmd:
        print("usage: crescent --launch-hook -- <game-command> [args...]", file=sys.stderr)
        return 2
    from .hook.preload_backend import launch_with_hook
    from .ipc import send_command

    # Best-effort wake a running Crescent GUI to listen on the preload socket.
    send_command("hook-listen-preload")
    try:
        return launch_with_hook(cmd)
    except Exception as e:
        print(f"crescent --launch-hook failed: {e}", file=sys.stderr)
        return 1


def _hook_scan(target: str) -> int:
    from .hook.proc_backend import ProcMemBackend
    be = ProcMemBackend()
    try:
        pid = int(target)
    except ValueError:
        pid = target
    try:
        be.attach(pid, lambda e: None)
        evs = be.poll(max_hits=20)
    except Exception as e:
        print(f"hook scan failed: {e}", file=sys.stderr)
        return 1
    finally:
        try:
            be.detach()
        except Exception:
            pass
    for e in evs:
        print(f"{e.address}\t{e.text[:120]}")
    print(f"hits={len(evs)}")
    return 0


def _ipc_only(cmd: str) -> int:
    from .ipc import send_command
    ok, detail = send_command(cmd)
    if ok:
        if detail:
            print(detail)
        return 0
    print(f"crescent: no running GUI instance to handle --{cmd}", file=sys.stderr)
    return 1


def _ocr_once() -> int:
    """Headless single pass: capture -> OCR -> translate -> print/notify.

    Designed for compositor keybinds.
    """
    import shutil
    import subprocess

    from .config import AppConfig, Profile
    from .pipeline import CaptureService, TranslationPipeline

    cfg = AppConfig.load()
    profile = Profile.load(cfg.active_profile)

    if getattr(profile, "region_window_local", False):
        print(
            "crescent: active profile uses a window-local region — run the GUI "
            "with the window pinned or pick a screen region for standalone --ocr-once",
            file=sys.stderr,
        )
        return 1

    cap = CaptureService(backend=cfg.capture_backend).grab(profile)
    if cap is None:
        print("crescent: capture failed; grim, portal, or mss unavailable", file=sys.stderr)
        return 1

    pipeline = TranslationPipeline(cfg, profile)
    pipeline.warmup()
    res = pipeline.run(cap.png, [], capture_backend=cap.backend, capture_ms=cap.ms)
    if res.skipped:
        print("crescent: no text found", file=sys.stderr)
        return 1
    if res.error or not res.dst:
        print("crescent: translation failed: " + (res.error or "empty result"), file=sys.stderr)
        return 1

    print(res.src)
    print(res.dst)
    if shutil.which("notify-send"):
        try:
            subprocess.run(["notify-send", "-a", "crescent", "--", res.src[:120],
                            res.dst[:400]], timeout=5, check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    return 0


def _engines() -> int:
    from .capture.portal import diagnose as portal_diagnose
    from .ocr.manga import MangaOcrEngine
    from .ocr.rapid import RapidOcrEngine
    try:
        from .ocr.tesseract import available as tess_available
        from .ocr.tesseract import langs_available
        tess_ok, tess_langs = bool(tess_available()), langs_available()
    except Exception:
        tess_ok, tess_langs = False, []
    print(f"rapid available={RapidOcrEngine().available()} manga available={MangaOcrEngine().available()} tesseract available={tess_ok} {tess_langs[:8]}")
    print("translators: google, bing, mymemory, lingva, libre, deepl, ollama, llamacpp, openai-compat/llm:<model>, argos offline optional; ollama background-only; translategemma models auto-use their official prompt")
    try:
        from .translate.llamacpp import find_llama_server
        llama_bin = find_llama_server()
        print(f"llama-server: {llama_bin if llama_bin else 'not found on PATH'}")
    except Exception as exc:
        print(f"llama-server: error={exc}")
    try:
        from .translate.argos import diagnostics as argos_diag
        argos_info = argos_diag(import_check=False)
        argos_line = (f"argos translate: available={bool(argos_info.get('available'))} "
                      f"installed={bool(argos_info.get('installed'))}")
        if argos_info.get("error"):
            argos_line += f" error={argos_info['error']}"
        print(argos_line)
    except Exception as exc:
        print(f"argos translate: available=False error={exc}")
    try:
        from .dict import service as dict_service
        snap = dict_service.diagnostics()
        jm = snap.get("jmdict") or {}
        ym = snap.get("yomitan") or {}
        tk = snap.get("tokenizer") or {}
        print(
            f"dictionary: jmdict available={bool(jm.get('available'))} "
            f"entries={jm.get('entries')} yomitan={int(ym.get('count') or 0)} "
            f"tokenizer available={bool(tk.get('available'))}")
    except Exception as exc:
        print(f"dictionary: unavailable error={exc}")
    info = portal_diagnose()
    print(f"portal screencast: gi={info['gi']} gst={info['gst_namespace']} "
          f"init={info['gst_init']} pipewiresrc={info['pipewiresrc']}")
    if info["error"]:
        print(f"portal error: {info['error']}")
    if not info["typelibs"]:
        print("portal hint: Gst-1.0.typelib not found on GI_TYPELIB_PATH")
    try:
        from .config import AppConfig
        from .hook.setup import build_hook_setup_report
        cfg = AppConfig.load()
        report = build_hook_setup_report(
            str(getattr(cfg, "hook_lunahook_dir", "") or ""),
            str(getattr(cfg, "hook_textractor_dir", "") or ""),
        )
        print(f"hook setup: {report.summary()} flatpak={report.flatpak}")
        sandbox = report.sandbox_capabilities or {}
        if report.flatpak:
            print(f"sandbox: {sandbox.get('summary', '')}")
            print(
                "sandbox host helper: "
                f"available={bool(sandbox.get('host_helper_available'))} "
                f"ready={bool(sandbox.get('host_helper_ready'))} "
                f"spawn={bool(sandbox.get('flatpak_spawn_available'))}")
            print(f"sandbox nix fallback: {sandbox.get('nix_fallback_command', '')}")
        for label, item in (("lunahook", report.lunahook),
                            ("textractor", report.textractor)):
            if item.get("missing"):
                print(f"hook {label} missing: " + ", ".join(item["missing"]))
            if item.get("issues"):
                print(f"hook {label} issues: " + "; ".join(
                    str(i.get("detail") or "") for i in item["issues"]))
    except Exception as exc:
        print(f"hook setup: unavailable ({exc})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
