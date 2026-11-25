"""CLI entry."""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="crescent", description="Linux LunaTranslator alternative (OCR-first)")
    ap.add_argument("--help-engines", action="store_true", help="list OCR/translator availability")
    ap.add_argument("--hook-list", action="store_true", help="list attachable processes (needs frida)")
    ap.add_argument("--hook-scan", metavar="PID", help="one-shot procmem UTF-16LE scan of a process (no injection)")
    ap.add_argument("--ocr-once", action="store_true", help="one-shot OCR+translate (triggers running GUI if open, else headless)")
    ap.add_argument("--trigger", action="store_true", help="trigger capture/settle on running Crescent GUI (for compositor keybinds)")
    ap.add_argument("--toggle-pause", action="store_true", help="pause or resume the running Crescent GUI")
    ap.add_argument("--toggle-overlay", action="store_true", help="show or hide the running Crescent overlay")
    ap.add_argument("--headless", action="store_true", help="with --ocr-once/--trigger, force standalone headless pass even if GUI is running")
    ap.add_argument("--ui-smoke", action="store_true", help="load the QML UI offscreen and exit (CI)")
    ap.add_argument("--engine-stdio", action="store_true",
                    help="run the translation engine as a JSON-lines protocol on stdin/stdout (frontend hedge)")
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
    try:
        from .hook.frida_backend import FridaBackend
    except ImportError as e:
        print(f"hook backend unavailable: {e}", file=sys.stderr)
        return 2
    be = FridaBackend()
    if not be.available():
        print("frida not installed (pip extra 'hook'); attach unavailable", file=sys.stderr)
        return 2
    try:
        for p in be.list_processes()[:40]:
            print(f"{p['pid']}\t{p['name']}")
    except Exception as e:
        print(f"hook list failed: {e}", file=sys.stderr)
        return 1
    return 0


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

    Designed for compositor keybinds (no window, never steals focus).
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
            "(with the window pinned) or pick a screen region for standalone --ocr-once",
            file=sys.stderr,
        )
        return 1

    cap = CaptureService(backend=cfg.capture_backend).grab(profile)
    if cap is None:
        print("crescent: capture failed (grim/portal/mss unavailable)", file=sys.stderr)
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
            subprocess.run(["notify-send", "-a", "crescent", res.src[:120],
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
    print("translators: google, bing, mymemory, lingva, libre, deepl, ollama, openai-compat/llm:<model> (ollama background-only; translategemma models auto-use their official prompt)")
    info = portal_diagnose()
    print(f"portal screencast: gi={info['gi']} gst={info['gst_namespace']} "
          f"init={info['gst_init']} pipewiresrc={info['pipewiresrc']}")
    if info["error"]:
        print(f"portal error: {info['error']}")
    if not info["typelibs"]:
        print("portal hint: Gst-1.0.typelib not found on GI_TYPELIB_PATH")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
