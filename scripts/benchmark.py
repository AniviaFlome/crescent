#!/usr/bin/env python
"""Crescent OCR + translation benchmark — measurement, not pass/fail.

Run inside the dev shell from the repo root:

    nix develop -c .venv/bin/python scripts/benchmark.py
    nix develop -c .venv/bin/python scripts/benchmark.py --models v5 v6-small
    nix develop -c .venv/bin/python scripts/benchmark.py --download     # fetch missing presets
    nix develop -c .venv/bin/python scripts/benchmark.py --full-pipeline
    nix develop -c .venv/bin/python scripts/benchmark.py --translate   # network!
    nix develop -c .venv/bin/python scripts/benchmark.py --json out.json

Sections:

* OCR (default, offline unless --download): every rec-model preset
  benchmarked on rendered VN lines (JP/KO/EN, darkbox + Ace-Attorney
  styles) for quality (char similarity, 1-CER, exact rate, confidence)
  and speed (cold load, warm median, det/rec breakdown). Models missing
  from the cache are skipped with a note; --download fetches them once.
* --full-pipeline: the product path on full frames — detect_textbox ->
  portal crop -> pipeline run — reporting capture/OCR/total e2e latency.
* --translate (network): keyless providers (google, bing, mymemory,
  lingva; deepl joins when its key is configured) on reference pairs
  for JP->EN, EN->TR and KO->EN, reporting success, latency and chrF
  against inline reference translations.

Exit code is 0 unless the harness itself fails; a bad model or a
failing provider is data, not an error.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crescent.config import AppConfig, Profile, Region
from crescent.ocr.pipeline import OcrPipeline
from crescent.ocr.rapid import RapidOcrEngine
from crescent.ocr.recmodels import (
    PRESETS,
    _valid,
    _valid_dict,
    cache_dir,
    prepare_rec_model,
)
from crescent.textutils import normalize, text_similarity
from tests.vn_frames import _find_cjk_font, _vn_frame, text_strip

# -- line sets ---------------------------------------------------------------

LINE_SETS = {
    "jp": ("Japanese", [
        "「今日はとても良い天気ですね。」",
        "異議あり!この法廷は最高だ!",
        "そうだ、京都に行こう。",
        "少女は静かに微笑んだ。",
        "ふたりは幸せに暮らしました。",
        "スキマだけが真実だ。",
        "私、気になります!",
        "これは運命の出会いかもしれません。",
        "待っていたぞ、相棒!",
        "その真相、見破りました!",
        "今はまだ立ち去れません。",
        "彼女の正体は誰にも分からない。",
    ]),
    "ko": ("Korean", [
        "오늘은 날씨가 정말 좋네요.",
        "이의 있음! 이 법정은 최고다!",
        "소녀는 조용히 미소 지었다.",
        "둘은 행복하게 살았습니다.",
        "그렇다, 교토로 가자.",
        "이것은 운명적인 만남일지도 몰라.",
        "기다리고 있었다, 파트너!",
        "그 진상, 간파했습니다!",
    ]),
    "en": ("English", [
        "The rain finally stopped.",
        "Objection! This court is the best!",
        "Hold it right there, witness.",
        "Take that! The evidence speaks for itself!",
        "It's a beautiful day today, isn't it?",
        "The truth is out there, partner.",
    ]),
}

STYLES = ("darkbox", "aa")

TRANSLATION_SETS = [
    ("Japanese", "English", [
        ("今日はとても良い天気ですね。", "The weather is really nice today."),
        ("異議あり!この法廷は最高だ!", "Objection! This court is the best!"),
        ("少女は静かに微笑んだ。", "The girl smiled quietly."),
        ("ふたりは幸せに暮らしました。", "The two lived happily ever after."),
        ("そうだ、京都に行こう。", "That's it — let's go to Kyoto."),
        ("これは運命の出会いかもしれません。", "This might be a fated encounter."),
    ]),
    ("English", "Turkish", [
        ("The weather is really nice today.", "Bugün hava gerçekten çok güzel."),
        ("The girl smiled quietly.", "Kız sessizce gülümsedi."),
        ("It's a beautiful day today, isn't it?", "Bugün hava çok güzel, değil mi?"),
        ("The two lived happily ever after.", "İkisi sonsuza kadar mutlu yaşadı."),
        ("This might be a fated encounter.", "Bu kaderden bir karşılaşma olabilir."),
        ("Let's go eat.", "Hadi yemek yiyelim."),
    ]),
    ("Korean", "English", [
        ("오늘은 날씨가 정말 좋네요.", "The weather is really nice today."),
        ("이의 있음! 이 법정은 최고다!", "Objection! This court is the best!"),
        ("소녀는 조용히 미소 지었다.", "The girl smiled quietly."),
        ("둘은 행복하게 살았습니다.", "The two lived happily."),
        ("그렇다, 교토로 가자.", "That's it — let's go to Kyoto."),
        ("이것은 운명적인 만남일지도 몰라.", "This might be a fated encounter."),
    ]),
]


# -- metrics (stdlib only) ---------------------------------------------------

def _cer(hyp: str, ref: str) -> float:
    """Character error rate: levenshtein / len(ref), on normalized text."""
    hyp, ref = normalize(hyp or ""), normalize(ref)
    if not ref:
        return 0.0 if hyp == ref else 1.0
    prev = list(range(len(ref) + 1))
    for i, ch in enumerate(hyp, 1):
        cur = [i]
        for j in range(1, len(ref) + 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (ch != ref[j - 1])))
        prev = cur
    return prev[-1] / len(ref)


def _ngrams(text: str, n: int) -> dict[str, int]:
    text = f" {text} "
    out: dict[str, int] = {}
    for i in range(len(text) - n + 1):
        g = text[i:i + n]
        out[g] = out.get(g, 0) + 1
    return out


def chrf(hyp: str, ref: str, max_n: int = 6, beta: float = 2.0) -> float:
    """chrF (character n-gram F-beta, the WMT metric), scaled to 0..100."""
    beta_sq = beta * beta
    f_sum, n_used = 0.0, 0
    for n in range(1, max_n + 1):
        hg, rg = _ngrams(hyp or "", n), _ngrams(ref, n)
        total_h, total_r = sum(hg.values()), sum(rg.values())
        if not total_h or not total_r:
            continue
        matched = sum(min(c, rg.get(g, 0)) for g, c in hg.items())
        p, r = matched / total_h, matched / total_r
        if p + r > 0:
            f_sum += (1 + beta_sq) * r * p / (r + beta_sq * p)
        n_used += 1
    return 100.0 * f_sum / max(1, n_used)


# -- OCR benchmark -----------------------------------------------------------

def _resolve_model(name: str, download: bool):
    """-> (rec_model_path, rec_keys_path) or None when it must be skipped."""
    if name == "bundled":
        return ("", "")
    spec = PRESETS.get(name)
    if spec is None:
        raise SystemExit(f"unknown model preset: {name!r} "
                         f"(choose from {', '.join(['bundled'] + sorted(PRESETS))})")
    d = cache_dir()
    onnx, dct = d / spec["onnx_file"], d / spec["dict_file"]
    if (_valid(onnx, spec["min_onnx_bytes"])
            and _valid_dict(dct, spec["min_dict_lines"])):
        return str(onnx), str(dct)
    if download:
        _kind, mp, kp = prepare_rec_model(name)
        if mp:
            return mp, kp
    return None


def _build_pipe(name: str, rec: tuple[str, str]) -> OcrPipeline:
    model_path, keys_path = rec
    engine = RapidOcrEngine(
        rec_model_path=model_path or None,
        rec_keys_path=keys_path or None,
        split_wide_lines=(name == "english"))
    return OcrPipeline(mode="rapid", rapid=engine)


def run_ocr(args, font: str | None, report: dict) -> None:
    quality_rows, speed_rows = [], []
    for name in args.models:
        rec = _resolve_model(name, args.download)
        if rec is None:
            print(f"  [skip] {name}: model not in cache (use --download)")
            continue
        pipe = _build_pipe(name, rec)
        first_line = LINE_SETS["jp"][1][0]
        t0 = time.perf_counter()
        pipe.run(text_strip(first_line, font_path=font))
        cold = (time.perf_counter() - t0) * 1000.0
        for key in args.sets:
            _src_lang, lines = LINE_SETS[key]
            for style in STYLES:
                sims, cers, confs, exact, reads = [], [], [], 0, []
                for line in lines:
                    res = pipe.run(text_strip(line, style, font_path=font))
                    sims.append(text_similarity(res.text, line))
                    cers.append(_cer(res.text, line))
                    confs.append(res.confidence)
                    exact += int(res.text == line)
                    reads.append({"line": line, "read": res.text})
                quality_rows.append({
                    "model": name, "set": key, "style": style,
                    "sim": round(statistics.mean(sims), 3),
                    "acc": round(max(0.0, 1 - statistics.mean(cers)), 3),
                    "exact": f"{exact}/{len(lines)}",
                    "conf": round(statistics.mean(confs), 3),
                    "reads": reads,
                })
            # warm speed: median over --runs on the first line, darkbox
            strip = text_strip(lines[0], font_path=font)
            pipe.run(strip)
            times, dets, recs = [], [], []
            for _ in range(args.runs):
                res = pipe.run(strip)
                times.append(res.stage_ms.get("det", 0)
                              + res.stage_ms.get("rec", 0))
                dets.append(res.stage_ms.get("det", 0))
                recs.append(res.stage_ms.get("rec", 0))
            med = statistics.median
            speed_rows.append({
                "model": name, "set": key, "cold_ms": round(cold),
                "warm_ms": round(med(times)),
                "det_ms": round(med(dets)), "rec_ms": round(med(recs)),
            })
    report["ocr_quality"] = quality_rows
    report["ocr_speed"] = speed_rows

    print("\n== OCR quality (char-sim / 1-CER / exact / conf) ==")
    print(f"  {'model':12} {'set':4} {'style':8} {'sim':>5} {'1-CER':>6} "
          f"{'exact':>6} {'conf':>5}")
    for r in quality_rows:
        print(f"  {r['model']:12} {r['set']:4} {r['style']:8} "
              f"{r['sim']:5.3f} {r['acc']:6.3f} {r['exact']:>6} "
              f"{r['conf']:5.3f}")
    print("\n== OCR speed (ms; cold = load + first read) ==")
    print(f"  {'model':12} {'set':4} {'cold':>6} {'warm':>6} {'det':>5} {'rec':>5}")
    for r in speed_rows:
        print(f"  {r['model']:12} {r['set']:4} {r['cold_ms']:6} "
              f"{r['warm_ms']:6} {r['det_ms']:5} {r['rec_ms']:5}")


def run_full_pipeline(font: str | None, report: dict) -> None:
    """Product path on full frames: detect -> portal crop -> pipeline run."""
    from crescent.capture.region import detect_textbox
    from crescent.pipeline import CaptureService, TranslationPipeline
    from crescent.translate.base import TranslateResult
    from crescent.translate.chain import ChainResult
    from tests.vn_frames import H, W, _window_envelope

    class _StubChain:
        def translate(self, text, src="Japanese", dst="English", context=None):
            return ChainResult(TranslateResult("stub", "stub"), [], [],
                               total_ms=1)

    service = CaptureService(wayland=True)
    rows = []
    for key in ("jp", "ko", "en"):
        src_lang, lines = LINE_SETS[key]
        line = lines[0]
        for label, rec_model in (("auto", ""), ("bundled", "bundled")):
            cfg = AppConfig(src_lang=src_lang, dst_lang="English",
                            auto_detect_lang=False, ocr_rec_model=rec_model)
            pipe = TranslationPipeline(
                cfg, Profile(name="bench", region=Region(0, 0, W, H)),
                chain=_StubChain())
            full = _vn_frame(line, font_path=font)
            envelope = _window_envelope(full)
            t0 = time.perf_counter()
            box = detect_textbox(full)
            cap = service.grab(Profile(name="bench", region=Region(*box)),
                               envelope)
            crop = cap.png if cap else full
            pre_ms = (time.perf_counter() - t0) * 1000.0
            res = pipe.run(crop)
            total = (time.perf_counter() - t0) * 1000.0
            rows.append({
                "set": key, "engine": res.ocr_engine, "model_setting": label,
                "detect_crop_ms": round(pre_ms),
                "ocr_ms": res.timings["ocr"], "total_ms": round(total),
                "read": res.src,
            })
    report["full_pipeline"] = rows
    print("\n== full pipeline (frame -> detect -> crop -> OCR) ==")
    print("  (auto mode falls back to MangaOCR when rapid reads nothing —")
    print("   a bundled-model row on an unsupported language is slow on purpose)")
    print(f"  {'set':4} {'setting':8} {'engine':12} {'detect+crop':>11} "
          f"{'ocr':>6} {'total':>6}  read")
    for r in rows:
        print(f"  {r['set']:4} {r['model_setting']:8} {r['engine']:12} "
              f"{r['detect_crop_ms']:11} {r['ocr_ms']:6} {r['total_ms']:6}"
              f"  {r['read']!r}")


# -- translation benchmark ---------------------------------------------------

def _providers() -> list[tuple[str, object]]:
    from crescent.translate.bing import BingFreeTranslator
    from crescent.translate.google import GoogleFreeTranslator
    from crescent.translate.lingva import LingvaTranslator
    from crescent.translate.mymemory import MyMemoryTranslator
    from crescent.translate.ollama import is_translategemma
    cfg = AppConfig.load()
    out = [("google", GoogleFreeTranslator()),
           ("bing", BingFreeTranslator()),
           ("mymemory", MyMemoryTranslator()),
           ("lingva", LingvaTranslator(host=getattr(cfg, "lingva_host", "") or "https://lingva.ml"))]
    if getattr(cfg, "deepl_api_key", ""):
        from crescent.translate.deepl import DeepLTranslator
        out.append(("deepl", DeepLTranslator(api_key=cfg.deepl_api_key)))
    # local: TranslateGemma via Ollama, included only when the daemon has
    # a translategemma model pulled — a missing daemon omits the row.
    try:
        import json as _json
        import urllib.request as _url
        with _url.urlopen(cfg.ollama_host.rstrip("/") + "/api/tags",
                          timeout=2) as r:
            tags = _json.loads(r.read().decode())
        tg = next((m.get("name", "") for m in tags.get("models", [])
                   if is_translategemma(m.get("name", ""))), None)
        if tg:
            from crescent.translate.ollama import OllamaTranslateGemmaTranslator
            out.append(("translategemma",
                        OllamaTranslateGemmaTranslator(model=tg)))
    except Exception:
        pass
    return out


def run_translation(args, report: dict) -> None:
    rows = []
    providers = _providers()
    if getattr(args, "providers", None):
        wanted = {p.strip().lower() for p in args.providers.split(",")}
        providers = [(n, p) for n, p in providers if n in wanted]
    for name, provider in providers:
        for src, dst, pairs in TRANSLATION_SETS:
            lat, chfs, ok, samples = [], [], 0, []
            for text, ref in pairs:
                t0 = time.perf_counter()
                try:
                    out = provider.translate(text, src, dst)
                    ms = (time.perf_counter() - t0) * 1000.0
                    ok += 1
                    lat.append(ms)
                    chfs.append(chrf(out.text, ref))
                    samples.append({"src": text, "got": out.text, "ref": ref,
                                    "chrf": round(chfs[-1], 1),
                                    "ms": round(ms)})
                except Exception as e:
                    samples.append({"src": text, "error": str(e)[:120]})
            rows.append({
                "provider": name, "pair": f"{src}->{dst}",
                "ok": f"{ok}/{len(pairs)}",
                "chrf": round(statistics.mean(chfs), 1) if chfs else None,
                "ms": round(statistics.median(lat)) if lat else None,
                "samples": samples,
            })
    report["translation"] = rows
    print("\n== translation (network; chrF vs inline references) ==")
    print(f"  {'provider':10} {'pair':18} {'ok':>6} {'chrF':>6} {'ms':>6}")
    for r in rows:
        chrf_s = f"{r['chrf']:.1f}" if r["chrf"] is not None else "-"
        ms_s = str(r["ms"]) if r["ms"] is not None else "-"
        print(f"  {r['provider']:10} {r['pair']:18} {r['ok']:>6} "
              f"{chrf_s:>6} {ms_s:>6}")
        if r["ok"].startswith("0/"):
            first_err = next((s.get("error") for s in r["samples"]
                              if s.get("error")), "unknown error")
            print(f"      first error: {first_err}")


# -- entry --------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", nargs="+", default=[
        "bundled", "v5", "v5-server", "v6-small", "v6-medium",
        "korean", "english"],
        help="rec models to benchmark (default: all presets)")
    ap.add_argument("--sets", nargs="+", choices=list(LINE_SETS),
                    default=list(LINE_SETS), help="line sets to benchmark")
    ap.add_argument("--runs", type=int, default=7,
                    help="warm timing repetitions per model/set (default 7)")
    ap.add_argument("--download", action="store_true",
                    help="fetch missing preset models once (offline by default)")
    ap.add_argument("--full-pipeline", action="store_true",
                    help="also benchmark detect -> crop -> OCR on full frames")
    ap.add_argument("--translate", action="store_true",
                    help="benchmark translation providers (hits the network)")
    ap.add_argument("--providers", default="",
                    help="comma-separated subset for --translate "
                         "(default: google,bing,mymemory,lingva +deepl if keyed)")
    ap.add_argument("--json", default="",
                    help="write the full report (incl. per-line reads) as JSON")
    args = ap.parse_args()

    font = _find_cjk_font()
    if font is None:
        print("no CJK font found: lines render as glyph blocks; quality "
              "numbers will be meaningless (set CRESCENT_TEST_CJK_FONT)")
    report: dict = {"font": font, "runs": args.runs}

    print("== OCR benchmark ==")
    run_ocr(args, font, report)
    if args.full_pipeline:
        run_full_pipeline(font, report)
    if args.translate:
        run_translation(args, report)

    if args.json:
        Path(args.json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8")
        print(f"\nreport written to {args.json}")


if __name__ == "__main__":
    main()
