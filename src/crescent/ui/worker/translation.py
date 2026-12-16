"""Text, one-shot screen/image, and file translation jobs for the worker."""
from __future__ import annotations

import queue
from pathlib import Path
from threading import Thread

from ...capture.imagefile import is_image_path, load_image_file
from ...config import AppConfig, Profile, Region
from ._compat import resolve_root_symbol
from .cancellation import InputCancellation, _JobCancelled
from .translation_memory import memory_lookup as default_memory_lookup


def _config_cls():
    return resolve_root_symbol("AppConfig", AppConfig)


def _profile_cls():
    return resolve_root_symbol("Profile", Profile)


def _region_cls():
    return resolve_root_symbol("Region", Region)


def translate_input(request_id: int, job, *, pipeline, capture, emit_ready,
                    emit_progress, emit_stage, cap_image, memory_lookup=None,
                    oneshot_fn=None, file_fn=None):
    """Translate text/files/images using the configured pipeline, off-UI."""
    if memory_lookup is None:
        memory_lookup = default_memory_lookup
    if oneshot_fn is None:
        oneshot_fn = translate_oneshot
    if file_fn is None:
        file_fn = translate_file
    cancel = job["cancel"]
    if cancel.is_set():
        return
    kind = str(job.get("kind") or "")
    if kind == "image":
        title = "Image translation failed"
    elif kind == "region":
        title = "Screen area translation failed"
    elif "path" in job:
        title = "File translation failed"
    else:
        title = "Translation failed"
    try:
        if pipeline is None:
            raise RuntimeError("Pipeline not configured")
        cfg = _config_cls().from_dict(job["cfg"])
        profile = _profile_cls().from_dict(job["profile"])
        chain = pipeline.chain
        memory_path = str(job.get("translation_memory_path", "") or "")
        image_path_fn = resolve_root_symbol("is_image_path", is_image_path)
        if kind == "" and "path" in job and image_path_fn(job["path"]):
            kind = "image"
            title = "Image translation failed"
            job = {**job, "kind": "image",
                   "image_path": job["path"]}
        if kind in ("image", "region"):
            result = oneshot_fn(
                request_id, job, cfg, profile, cancel,
                pipeline=pipeline, capture=capture,
                emit_stage=emit_stage, cap_image=cap_image)
        elif "path" in job:
            result = file_fn(
                job["path"], cfg, profile, chain, cancel,
                memory_path=memory_path,
                on_progress=lambda progress: emit_progress(
                    request_id, progress),
                memory_lookup=memory_lookup)
        else:
            from ...config import parse_replace_rules
            from ...textprocess import TextProcessor

            text = job["text"]
            is_hook = job.get("engine") == "hook"
            try:
                tp = TextProcessor(
                    remove_controls=bool(getattr(cfg, "tp_remove_controls", True)),
                    normalize_unicode=bool(getattr(cfg, "tp_normalize_unicode", True)),
                    strip_html_tags=bool(getattr(cfg, "tp_strip_html", True)),
                    strip_brace_furigana=bool(getattr(cfg, "tp_strip_braces", True)),
                    collapse_newlines=bool(getattr(cfg, "tp_collapse_newlines", True)),
                    dedup_chars=bool(is_hook or getattr(cfg, "tp_dedup", True)),
                    dedup_lines=bool(is_hook or getattr(cfg, "tp_dedup", True)),
                    dedup_progressive=bool(is_hook or getattr(cfg, "tp_dedup", True)),
                    rules=parse_replace_rules(getattr(cfg, "replace_rules_text", "")),
                )
                text = tp.process(text) or text
            except Exception:
                pass
            dst = (cfg.dst_for(profile) or "").strip()
            if not dst:
                raise RuntimeError(
                    "No target language set — select a target language in the header or Settings → Translation"
                )
            src, detected = cfg.resolve_src_lang(profile, text)
            if not src:
                raise RuntimeError(
                    "No source language set — select a source language or enable Auto-detect"
                )
            memory_hit = memory_lookup(
                chain, src, dst, text, memory_path)
            if memory_hit is not None:
                result = {"src": text, "dst": memory_hit,
                          "provider": "memory", "engine": job["engine"],
                          "src_lang": detected, "dst_lang": dst}
            else:
                out = chain.translate(text, src, dst, list(job["context"]))
                if out.result is None:
                    raise RuntimeError("All translators failed:\n" + "\n".join(out.errors))
                result = {"src": text, "dst": out.result.text,
                          "provider": out.result.provider, "engine": job["engine"],
                          "src_lang": detected, "dst_lang": dst}
        if result is not None and not cancel.is_set():
            emit_ready(request_id, result)
    except Exception as e:
        if not cancel.is_set():
            emit_ready(request_id, {"error": str(e), "title": title})


def translate_oneshot(request_id: int, job: dict, cfg: AppConfig,
                      profile: Profile, cancel: InputCancellation, *,
                      pipeline, capture, emit_stage, cap_image):
    """One-shot OCR+translation for a temp screen rect or image file.

    Never touches the active profile region, frame gate, periodic hash or
    the pipeline's live dedup state; cancellation is checked at every
    stage boundary and a cancelled job emits nothing.
    """
    kind = str(job.get("kind") or "")
    title = ("Image translation failed" if kind == "image"
             else "Screen area translation failed")

    def check_cancel() -> None:
        if cancel.is_set():
            raise _JobCancelled()

    def on_stage(stage: str) -> None:
        check_cancel()
        emit_stage(request_id, stage)

    check_cancel()
    if kind == "image":
        path = str(job.get("image_path") or job.get("path") or "")
        loader = resolve_root_symbol("load_image_file", load_image_file)
        png = loader(path)
        check_cancel()
        backend, capture_ms = "image", 0
    elif kind == "region":
        try:
            x, y, w, h = (int(v) for v in (job.get("rect") or ()))
        except Exception as exc:
            raise ValueError("Invalid screen rectangle") from exc
        if w <= 10 or h <= 10:
            raise ValueError("Screen rectangle is too small")
        tmp_profile = _profile_cls().from_dict(dict(job.get("profile") or {}))
        tmp_profile.region = _region_cls()(x=x, y=y, w=w, h=h)
        tmp_profile.region_window_local = bool(job.get("window_local", False))
        check_cancel()
        emit_stage(request_id, "capture")
        cap = capture.grab(tmp_profile, job.get("portal_frame"))
        check_cancel()
        if cap is None:
            raise RuntimeError(
                "No capture backend. Try Pick region, portal, grim or mss.")
        png = cap_image(cap)
        backend, capture_ms = cap.backend, cap.ms
    else:
        raise ValueError("Unknown one-shot job")

    res = pipeline.run_oneshot(
        png, list(job.get("context") or []),
        capture_backend=backend, capture_ms=capture_ms,
        on_stage=on_stage)
    check_cancel()
    if getattr(res, "error", ""):
        return {"error": str(res.error), "title": title}
    if not getattr(res, "dst", ""):
        if getattr(res, "src", ""):
            return {"error": "No translatable text detected", "title": title}
        return {"error": "No text detected", "title": title}
    try:
        dst_lang = (cfg.dst_for(profile) or "").strip()
    except Exception:
        dst_lang = ""
    return {
        "src": res.src,
        "dst": res.dst,
        "provider": res.provider,
        "engine": res.ocr_engine or ("image" if kind == "image" else "region"),
        "src_lang": getattr(res, "detected_lang", "") or "",
        "dst_lang": dst_lang,
        "confidence": float(getattr(res, "confidence", 0.0) or 0.0),
        "latency_ms": int((getattr(res, "timings", None) or {}).get("total", 0)),
        "timings": dict(getattr(res, "timings", None) or {}),
        "boxes": list(getattr(res, "boxes", None) or []),
        "capture_png": bytes(getattr(res, "png", b"") or b""),
        "capture_width": int(getattr(res, "capture_width", 0) or 0),
        "capture_height": int(getattr(res, "capture_height", 0) or 0),
        "ocr": True,
        "kind": kind,
    }


def translate_file(path: str, cfg: AppConfig, profile: Profile, chain, cancel,
                   *, memory_path: str | None = None, on_progress=None,
                   memory_lookup=None):
    from ...textio.filetrans import entry_locators, iter_file_texts, write_translated

    if memory_lookup is None:
        memory_lookup = default_memory_lookup

    def report_progress(completed: int, total: int, stage: str) -> None:
        if on_progress is None or cancel.is_set():
            return
        try:
            on_progress({
                "completed": max(0, int(completed)),
                "total": max(0, int(total)),
                "stage": str(stage or ""),
            })
        except Exception:
            pass

    if cancel.is_set():
        return {}
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    pairs = iter_file_texts(p)
    if not pairs:
        raise ValueError("No translatable lines found")
    _, detected = cfg.resolve_src_lang(profile, "\n".join(t for _, t in pairs[:3]))
    dst = (cfg.dst_for(profile) or "").strip()
    if not dst:
        raise ValueError(
            "No target language set — select a target language in the header or Settings → Translation"
        )
    if not cfg.auto_detect_lang and not (cfg.src_for(profile) or "").strip():
        raise ValueError(
            "No source language set — select a source language or enable Auto-detect"
        )
    locators = entry_locators(p)

    def _one(index: int, key: str, line: str):
        if cancel.is_set():
            return None
        try:
            src, _ = cfg.resolve_src_lang(profile, line)
            if cancel.is_set():
                return None
            if not src:
                raise ValueError(
                    "No source language set — select a source language or enable Auto-detect"
                )
            memory_hit = memory_lookup(
                chain, src, dst, line, memory_path)
            if cancel.is_set():
                return None
            if memory_hit is not None:
                return index, key, memory_hit, True, "", "memory"
            # TranslatorChain.translate has no cancellation token, so an
            # in-flight provider request (and its cache store inside the
            # chain) cannot be interrupted. Check before each line and
            # after it returns so cancelled work is discarded and no new
            # line starts once cancellation is set.
            out = chain.translate(line, src, dst, None)
            if cancel.is_set():
                return None
            if out.result is not None and str(out.result.text or "").strip():
                return index, key, str(out.result.text), True, "", out.result.provider
            errs = getattr(out, "errors", None) or []
            return index, key, line, False, "; ".join(str(e) for e in errs) or "empty result", ""
        except Exception as exc:
            if cancel.is_set():
                return None
            return index, key, line, False, str(exc), ""

    total = len(pairs)
    if cancel.is_set():
        return {}
    report_progress(0, total, "translating")
    results: list[tuple | None] = [None] * total
    max_workers = min(4, total) if total > 1 else 1
    task_q: queue.Queue = queue.Queue()
    for i, (key, line) in enumerate(pairs):
        task_q.put((i, key, line))
    done_q: queue.Queue = queue.Queue()

    def _worker() -> None:
        # Daemon threads keep a cancelled batch from blocking process
        # shutdown while an in-flight provider call waits on a timeout.
        # Queued lines are never started after cancel is set.
        while not cancel.is_set():
            try:
                index, key, line = task_q.get_nowait()
            except queue.Empty:
                return
            if cancel.is_set():
                return
            res = _one(index, key, line)
            if res is not None and not cancel.is_set():
                done_q.put((index, res))

    threads = [
        Thread(target=_worker, name=f"crescent-filetrans-{n}", daemon=True)
        for n in range(max_workers)
    ]
    for thread in threads:
        thread.start()

    completed = 0
    while completed < total:
        if cancel.is_set():
            break
        try:
            index, res = done_q.get(timeout=0.05)
        except queue.Empty:
            if not any(thread.is_alive() for thread in threads):
                break
            continue
        results[index] = res
        completed += 1
        report_progress(completed, total, "translating")
    if cancel.is_set() or completed < total:
        return {}
    for thread in threads:
        thread.join()

    translated: list[tuple[str, str]] = []
    failures: list[tuple[str, str]] = []
    first_provider = "file"
    for i, (key, line) in enumerate(pairs):
        res = results[i]
        if res is None:
            translated.append((key, line))
            failures.append((locators.get(key, key), "missing result"))
            continue
        _idx, _key, text, ok, err, provider = res
        if ok:
            translated.append((key, text))
            if first_provider == "file" and provider:
                first_provider = provider
        else:
            translated.append((key, line))
            failures.append((locators.get(key, key), err))
    if len(failures) == total:
        details = "; ".join(f"{loc}: {err}" for loc, err in failures[:8])
        raise RuntimeError(f"All {total} lines failed: {details}")
    if cancel.is_set():
        return {}
    report_progress(completed, total, "writing")
    dest = write_translated(p, translated, commit=cancel.commit_file)
    if dest is None:
        return {}
    if not failures:
        message = f"Translated {total} lines → {dest.name}"
    else:
        ids = ", ".join(loc for loc, _err in failures[:8])
        if len(failures) > 8:
            ids += f", +{len(failures) - 8} more"
        message = (f"Translated {total - len(failures)}/{total} lines → {dest.name} — "
                   f"{len(failures)} failed: {ids}")
    report_progress(total, total, "done")
    return {"src": pairs[0][1], "dst": translated[0][1],
            "provider": first_provider, "engine": "file", "src_lang": detected,
            "dst_lang": dst, "failed": len(failures), "message": message}
