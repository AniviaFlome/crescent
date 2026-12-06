#!/usr/bin/env python
"""Crescent OCR + translation benchmark — measurement, not pass/fail.

Run inside the dev shell from the repo root (or via ./scripts/benchmark.sh):

    ./scripts/benchmark.sh                         # OCR (most-used models) + translation
    ./scripts/benchmark.sh --suite ocr             # offline OCR only
    ./scripts/benchmark.sh --suite translate       # translation only (network)
    ./scripts/benchmark.sh --suite all             # OCR + full-pipeline + translation
    ./scripts/benchmark.sh --models all --download # fetch & test all presets
    ./scripts/benchmark.sh --verbose               # per-style & per-category detail
    ./scripts/benchmark.sh --json out.json         # full machine-readable report

Sections:

* ocr: most-used rec-model presets (bundled, v5, v6-small, korean, english)
  evaluated on clean (darkbox, aa) AND complex (translucent CG, busy_bg,
  multiline, small_lowcontrast) game-text renders. Default output is a single
  compact summary table merging accuracy and latency.
* pipeline: end-to-end detect_textbox -> portal crop -> pipeline run on both
  clean and complex-background 1280x720 VN frames across multiple lines.
* translate: keyless providers (google, bing, mymemory, lingva) plus any
  configured local/keyed providers (deepl, libre, ollama/translategemma) on
  categorized game-text reference pairs (JP->EN, EN->TR, KO->EN), summarized
  as one compact row per provider.

Exit code is 0 unless the harness itself fails; a bad model or a failing
provider is data, not an error.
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
from tests.vn_frames import (
    ALL_STYLES,
    CLEAN_STYLES,
    COMPLEX_STYLES,
    _find_cjk_font,
    _vn_frame,
    _vn_frame_complex,
    text_strip,
)

# -- model presets -----------------------------------------------------------

DEFAULT_MODELS = ["bundled", "v5", "v6-small", "korean", "english"]
ALL_MODELS = [
    "bundled", "v5", "v5-server", "v6-small", "v6-medium", "korean", "english",
]

# Scripts each preset is intended to read; avoids cluttering default output
# with 0% cross-script rows (override with --all-combinations).
MODEL_RELEVANT_SETS: dict[str, tuple[str, ...]] = {
    "bundled": ("jp", "en"),
    "v5": ("jp", "en"),
    "v5-server": ("jp", "en"),
    "v6-small": ("jp", "en"),
    "v6-medium": ("jp", "en"),
    "korean": ("ko",),
    "english": ("en",),
}

# -- OCR line sets -----------------------------------------------------------

LINE_SETS: dict[str, tuple[str, list[str]]] = {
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
        "「……本当なの？信じられないよ。」",
        "HP 1280/2400 MP 340 Lv.42",
        "古びた鍵を手に入れた。北の塔の扉が開くかもしれない。",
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
        "\"……정말이야? 믿을 수 없어.\"",
        "HP 1280/2400 MP 340 Lv.42",
        "낡은 열쇠를 손에 넣었다. 북쪽 탑의 문이 열릴지도 모른다.",
    ]),
    "en": ("English", [
        "The rain finally stopped.",
        "Objection! This court is the best!",
        "Hold it right there, witness.",
        "Take that! The evidence speaks for itself!",
        "It's a beautiful day today, isn't it?",
        "The truth is out there, partner.",
        "\"...Wait, are you sure about this?\"",
        "HP 1280/2400 MP 340 Lv.42",
        "You obtained the Rusty Key. It might open the northern tower gate.",
        "CRITICAL HIT! The shadow dragon staggers backward in pain.",
    ]),
}

MULTILINE_SETS: dict[str, list[str]] = {
    "jp": [
        "「もうすぐ夜が明けるね。」\n「急がないと、門が閉まってしまう。」",
        "古びた日記のページが風に揺れている。\n最後の行には見覚えのある名前が書かれていた。",
        "【システム】\nセーブデータを上書きしてもよろしいですか？",
    ],
    "ko": [
        "\"곧 날이 밝겠네.\"\n\"서두르지 않으면 문이 닫혀 버려.\"",
        "낡은 일기장의 페이지가 바람에 흔들리고 있다.\n마지막 줄에는 낯익은 이름이 적혀 있었다.",
        "[시스템]\n저장 데이터를 덮어쓰시겠습니까?",
    ],
    "en": [
        "\"Dawn is breaking soon.\"\n\"Hurry, or the city gates will close.\"",
        "The pages of the old journal flutter in the wind.\nA familiar name is written on the final line.",
        "[System]\nOverwrite existing save slot 3?",
    ],
}

# -- Translation reference sets (src, dst, [(category, source, reference)]) --

TRANSLATION_SETS: list[tuple[str, str, list[tuple[str, str, str]]]] = [
    ("Japanese", "English", [
        ("dialogue", "今日はとても良い天気ですね。", "The weather is really nice today."),
        ("dialogue", "少女は静かに微笑んだ。", "The girl smiled quietly."),
        ("dialogue", "ふたりは幸せに暮らしました。", "The two lived happily ever after."),
        ("dialogue", "「……本当なの？信じられないよ。」", "\"...Is that really true? I can't believe it.\""),
        ("idiom", "異議あり!この法廷は最高だ!", "Objection! This court is the best!"),
        ("idiom", "そうだ、京都に行こう。", "That's it — let's go to Kyoto."),
        ("idiom", "待っていたぞ、相棒!", "I've been waiting for you, partner!"),
        ("idiom", "これは運命の出会いかもしれません。", "This might be a fated encounter."),
        ("rpg_ui", "古びた鍵を手に入れた。", "You obtained the Rusty Key."),
        ("rpg_ui", "セーブデータを上書きしてもよろしいですか？", "Are you sure you want to overwrite the save data?"),
        ("long", "もうすぐ夜が明けるから、急がないと門が閉まってしまう。", "Dawn is breaking soon, so if we don't hurry, the gate will close."),
        ("long", "彼女の正体は誰にも分からないが、きっと重要な秘密を隠している。", "Nobody knows her true identity, but she is surely hiding an important secret."),
    ]),
    ("English", "Turkish", [
        ("dialogue", "The weather is really nice today.", "Bugün hava gerçekten çok güzel."),
        ("dialogue", "The girl smiled quietly.", "Kız sessizce gülümsedi."),
        ("dialogue", "It's a beautiful day today, isn't it?", "Bugün hava çok güzel, değil mi?"),
        ("dialogue", "The two lived happily ever after.", "İkisi sonsuza kadar mutlu yaşadı."),
        ("idiom", "Let's go eat.", "Hadi yemek yiyelim."),
        ("idiom", "This might be a fated encounter.", "Bu kaderden bir karşılaşma olabilir."),
        ("idiom", "Hold it right there, witness.", "Orada dur, tanık."),
        ("idiom", "The evidence speaks for itself!", "Kanıtlar her şeyi açıkça gösteriyor!"),
        ("rpg_ui", "You obtained the Rusty Key.", "Paslı Anahtarı elde ettin."),
        ("rpg_ui", "Overwrite existing save data?", "Mevcut kayıt verisinin üzerine yazılsın mı?"),
        ("long", "Dawn is breaking soon, so hurry before the city gates close.", "Yakında şafak sökecek, bu yüzden şehir kapıları kapanmadan acele et."),
        ("long", "The shadow dragon staggers backward after taking a critical hit.", "Gölge ejderhası kritik bir darbe aldıktan sonra geriye doğru sendeliyor."),
    ]),
    ("Korean", "English", [
        ("dialogue", "오늘은 날씨가 정말 좋네요.", "The weather is really nice today."),
        ("dialogue", "소녀는 조용히 미소 지었다.", "The girl smiled quietly."),
        ("dialogue", "둘은 행복하게 살았습니다.", "The two lived happily."),
        ("dialogue", "\"……정말이야? 믿을 수 없어.\"", "\"...Really? I can't believe it.\""),
        ("idiom", "이의 있음! 이 법정은 최고다!", "Objection! This court is the best!"),
        ("idiom", "그렇다, 교토로 가자.", "That's it — let's go to Kyoto."),
        ("idiom", "기다리고 있었다, 파트너!", "I've been waiting for you, partner!"),
        ("idiom", "이것은 운명적인 만남일지도 몰라.", "This might be a fated encounter."),
        ("rpg_ui", "낡은 열쇠를 손에 넣었다.", "You obtained the old key."),
        ("rpg_ui", "저장 데이터를 덮어쓰시겠습니까?", "Do you want to overwrite the save data?"),
        ("long", "곧 날이 밝을 테니 서두르지 않으면 문이 닫혀 버린다.", "Dawn will break soon, so if we don't hurry, the gate will close."),
        ("long", "그녀의 정체는 아무도 모르지만 분명 중요한 비밀을 숨기고 있다.", "Nobody knows her identity, but she is certainly hiding an important secret."),
    ]),
]

PAIR_SHORT = {
    "Japanese->English": "JP->EN",
    "English->Turkish": "EN->TR",
    "Korean->English": "KO->EN",
}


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


def _acc_from_cers(cers: list[float]) -> float:
    if not cers:
        return 0.0
    return max(0.0, 1.0 - statistics.mean(cers))


# -- suite / model selection helpers -----------------------------------------

def parse_suites(suite_arg: str, *, full_pipeline: bool = False,
                 translate: bool = False, no_translate: bool = False) -> set[str]:
    """Resolve CLI suite selection into a subset of {'ocr', 'pipeline', 'translate'}."""
    valid = {"ocr", "pipeline", "translate"}
    tokens = [t.strip().lower() for t in (suite_arg or "").split(",") if t.strip()]
    suites: set[str] = set()
    for tok in tokens:
        if tok == "all":
            suites.update(valid)
        elif tok in valid:
            suites.add(tok)
        else:
            raise SystemExit(
                f"unknown suite: {tok!r} (choose from ocr, pipeline, translate, all)")
    if full_pipeline:
        suites.add("pipeline")
    if translate:
        suites.add("translate")
    if no_translate:
        suites.discard("translate")
    return suites


def resolve_model_list(models_arg: list[str]) -> list[str]:
    out: list[str] = []
    for item in models_arg:
        if item == "all":
            for m in ALL_MODELS:
                if m not in out:
                    out.append(m)
        elif item not in out:
            out.append(item)
    return out


# -- OCR benchmark -----------------------------------------------------------

def _resolve_model(name: str, download: bool):
    """-> (rec_model_path, rec_keys_path) or None when it must be skipped."""
    if name == "bundled":
        return ("", "")
    spec = PRESETS.get(name)
    if spec is None:
        raise SystemExit(f"unknown model preset: {name!r} "
                         f"(choose from {', '.join(ALL_MODELS)})")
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


def _lines_for_style(key: str, style: str) -> list[str]:
    if style == "multiline":
        return MULTILINE_SETS[key]
    return LINE_SETS[key][1]


def _ocr_exact(got: str, expected: str) -> bool:
    return normalize(got or "") == normalize(expected)


def summarize_ocr(quality_rows: list[dict], speed_rows: list[dict]) -> list[dict]:
    """Collapse per-(model, set, style) rows into one summary row per (set, model)."""
    speed_idx = {(r["model"], r["set"]): r for r in speed_rows}
    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in quality_rows:
        grouped.setdefault((row["set"], row["model"]), []).append(row)

    summary: list[dict] = []
    for (key, model), rows in grouped.items():
        clean_accs = [r["acc"] for r in rows if r["style"] in CLEAN_STYLES]
        complex_accs = [r["acc"] for r in rows if r["style"] in COMPLEX_STYLES]
        all_accs = [r["acc"] for r in rows]
        exact_hit = sum(r["exact_hit"] for r in rows)
        exact_total = sum(r["exact_total"] for r in rows)
        sp = speed_idx.get((model, key), {})
        summary.append({
            "set": key,
            "model": model,
            "clean_acc": round(statistics.mean(clean_accs), 4) if clean_accs else None,
            "complex_acc": round(statistics.mean(complex_accs), 4) if complex_accs else None,
            "overall_acc": round(statistics.mean(all_accs), 4) if all_accs else 0.0,
            "exact_pct": round(100.0 * exact_hit / max(1, exact_total), 1),
            "exact": f"{exact_hit}/{exact_total}",
            "warm_ms": sp.get("warm_ms"),
            "cold_ms": sp.get("cold_ms"),
            "det_ms": sp.get("det_ms"),
            "rec_ms": sp.get("rec_ms"),
        })
    return summary


def format_ocr_summary(summary_rows: list[dict]) -> str:
    lines = [
        "\n== OCR Summary (1-CER %, median ms) ==",
        (
            f"  {'set':4} {'model':11} {'clean':>7} {'complex':>8} "
            f"{'overall':>8} {'exact':>6} {'warm':>6} {'cold':>7}"
        ),
    ]
    for r in summary_rows:
        clean_s = f"{r['clean_acc'] * 100:6.1f}%" if r["clean_acc"] is not None else "     -"
        comp_s = f"{r['complex_acc'] * 100:7.1f}%" if r["complex_acc"] is not None else "      -"
        over_s = f"{r['overall_acc'] * 100:7.1f}%"
        warm_s = f"{r['warm_ms']}ms" if r["warm_ms"] is not None else "-"
        cold_s = f"{r['cold_ms']}ms" if r["cold_ms"] is not None else "-"
        lines.append(
            f"  {r['set']:4} {r['model']:11} {clean_s:>7} {comp_s:>8} "
            f"{over_s:>8} {r['exact_pct']:5.0f}% {warm_s:>6} {cold_s:>7}"
        )
    return "\n".join(lines)


def run_ocr(args, font: str | None, report: dict, *,
            pipe_builder=_build_pipe, model_resolver=_resolve_model) -> None:
    models = resolve_model_list(args.models)
    styles = tuple(args.styles) if getattr(args, "styles", None) else ALL_STYLES
    quality_rows: list[dict] = []
    speed_rows: list[dict] = []
    skipped: list[str] = []

    for name in models:
        rec = model_resolver(name, args.download)
        if rec is None:
            skipped.append(name)
            continue
        relevant = set(MODEL_RELEVANT_SETS.get(name, tuple(args.sets)))
        target_sets = [
            k for k in args.sets
            if getattr(args, "all_combinations", False) or k in relevant
        ]
        if not target_sets:
            continue

        pipe = pipe_builder(name, rec)
        first_line = LINE_SETS[target_sets[0]][1][0]
        t0 = time.perf_counter()
        pipe.run(text_strip(first_line, "darkbox", font_path=font))
        cold = (time.perf_counter() - t0) * 1000.0

        for key in target_sets:
            for style in styles:
                lines = _lines_for_style(key, style)
                sims, cers, confs, exact_hit, reads = [], [], [], 0, []
                for line in lines:
                    res = pipe.run(text_strip(line, style, font_path=font))
                    cer = _cer(res.text, line)
                    sims.append(text_similarity(res.text, line))
                    cers.append(cer)
                    confs.append(res.confidence)
                    exact_hit += int(_ocr_exact(res.text, line))
                    reads.append({
                        "line": line, "read": res.text,
                        "cer": round(cer, 3),
                    })
                quality_rows.append({
                    "model": name, "set": key, "style": style,
                    "sim": round(statistics.mean(sims), 3),
                    "acc": round(_acc_from_cers(cers), 4),
                    "exact": f"{exact_hit}/{len(lines)}",
                    "exact_hit": exact_hit,
                    "exact_total": len(lines),
                    "conf": round(statistics.mean(confs), 3),
                    "reads": reads,
                })

            # Warm speed across a representative mix of clean + complex strips.
            lines = LINE_SETS[key][1]
            speed_samples = [
                text_strip(lines[0], "darkbox", font_path=font),
                text_strip(lines[-1], "translucent", font_path=font),
                text_strip(lines[min(2, len(lines) - 1)], "busy_bg", font_path=font),
            ]
            pipe.run(speed_samples[0])
            times, dets, recs = [], [], []
            for run_idx in range(args.runs):
                strip = speed_samples[run_idx % len(speed_samples)]
                t_run = time.perf_counter()
                res = pipe.run(strip)
                wall_ms = (time.perf_counter() - t_run) * 1000.0
                det = res.stage_ms.get("det", 0)
                rec_ms = res.stage_ms.get("rec", 0)
                times.append((det + rec_ms) or wall_ms)
                dets.append(det)
                recs.append(rec_ms)
            med = statistics.median
            speed_rows.append({
                "model": name, "set": key, "cold_ms": round(cold),
                "warm_ms": round(med(times)),
                "det_ms": round(med(dets)), "rec_ms": round(med(recs)),
            })

    summary_rows = summarize_ocr(quality_rows, speed_rows)
    report["ocr_summary"] = summary_rows
    report["ocr_quality"] = quality_rows
    report["ocr_speed"] = speed_rows
    if skipped:
        report["ocr_skipped"] = skipped

    if skipped:
        print(f"  [skip] uncached models: {', '.join(skipped)} (use --download)")
    print(format_ocr_summary(summary_rows))

    if getattr(args, "verbose", False):
        print("\n-- OCR detail (per style) --")
        print(f"  {'set':4} {'model':11} {'style':18} {'1-CER':>7} {'exact':>7} {'conf':>6}")
        for r in quality_rows:
            print(f"  {r['set']:4} {r['model']:11} {r['style']:18} "
                  f"{r['acc'] * 100:6.1f}% {r['exact']:>7} {r['conf']:6.3f}")
        # Show up to 3 worst misreads per (set, model)
        print("\n-- OCR worst reads (top 3 per set/model) --")
        by_pair: dict[tuple[str, str], list[tuple[float, str, str, str]]] = {}
        for r in quality_rows:
            for rd in r["reads"]:
                if rd["cer"] > 0:
                    by_pair.setdefault((r["set"], r["model"]), []).append(
                        (rd["cer"], r["style"], rd["line"], rd["read"]))
        for (key, model), errs in by_pair.items():
            errs.sort(key=lambda x: -x[0])
            print(f"  [{key}/{model}]")
            for cer, st, expected, got in errs[:3]:
                print(f"    ({st}, CER={cer:.2f}) {expected!r} -> {got!r}")


# -- Full pipeline benchmark -------------------------------------------------

def run_full_pipeline(args, font: str | None, report: dict) -> None:
    """Product path on full 1280x720 frames (clean + complex) across multiple lines."""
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
    for key in args.sets:
        src_lang, lines = LINE_SETS[key]
        sample_lines = [lines[0], lines[min(3, len(lines) - 1)], lines[-1]]
        for label, rec_model in (("auto", ""), ("bundled", "bundled")):
            cfg = AppConfig(src_lang=src_lang, dst_lang="English",
                            auto_detect_lang=False, ocr_rec_model=rec_model)
            pipe = TranslationPipeline(
                cfg, Profile(name="bench", region=Region(0, 0, W, H)),
                chain=_StubChain())
            pre_times, ocr_times, tot_times, cers = [], [], [], []
            engine_seen = ""
            samples = []
            for idx, line in enumerate(sample_lines):
                for scene_name, renderer in (("clean", _vn_frame), ("complex", _vn_frame_complex)):
                    full = renderer(line, font_path=font)
                    envelope = _window_envelope(full)
                    t0 = time.perf_counter()
                    box = detect_textbox(full)
                    cap = service.grab(Profile(name="bench", region=Region(*box)),
                                       envelope)
                    crop = cap.png if cap else full
                    pre_ms = (time.perf_counter() - t0) * 1000.0
                    res = pipe.run(crop)
                    total = (time.perf_counter() - t0) * 1000.0
                    engine_seen = res.ocr_engine or engine_seen
                    pre_times.append(pre_ms)
                    ocr_times.append(res.timings["ocr"])
                    tot_times.append(total)
                    cer = _cer(res.src, line)
                    cers.append(cer)
                    samples.append({
                        "scene": scene_name, "line": line, "read": res.src,
                        "cer": round(cer, 3), "total_ms": round(total),
                        "idx": idx,
                    })
            rows.append({
                "set": key,
                "model_setting": label,
                "engine": engine_seen,
                "acc": round(_acc_from_cers(cers), 4),
                "detect_crop_ms": round(statistics.median(pre_times)),
                "ocr_ms": round(statistics.median(ocr_times)),
                "total_ms": round(statistics.median(tot_times)),
                "samples": samples,
            })

    report["full_pipeline"] = rows
    print("\n== Full Pipeline (clean + complex 720p frames, median ms) ==")
    print(f"  {'set':4} {'setting':8} {'engine':12} {'1-CER':>7} "
          f"{'detect+crop':>12} {'ocr':>6} {'total':>7}")
    for r in rows:
        print(f"  {r['set']:4} {r['model_setting']:8} {r['engine']:12} "
              f"{r['acc'] * 100:6.1f}% {r['detect_crop_ms']:10}ms "
              f"{r['ocr_ms']:4}ms {r['total_ms']:5}ms")


# -- Translation benchmark ---------------------------------------------------

def _providers() -> list[tuple[str, object]]:
    from crescent.translate.bing import BingFreeTranslator
    from crescent.translate.google import GoogleFreeTranslator
    from crescent.translate.lingva import LingvaTranslator
    from crescent.translate.mymemory import MyMemoryTranslator
    from crescent.translate.ollama import is_translategemma

    cfg = AppConfig.load()
    out: list[tuple[str, object]] = [
        ("google", GoogleFreeTranslator()),
        ("bing", BingFreeTranslator()),
        ("mymemory", MyMemoryTranslator()),
        ("lingva", LingvaTranslator(
            host=getattr(cfg, "lingva_host", "") or "https://lingva.ml")),
    ]
    if getattr(cfg, "deepl_api_key", ""):
        from crescent.translate.deepl import DeepLTranslator
        out.append(("deepl", DeepLTranslator(api_key=cfg.deepl_api_key)))
    if getattr(cfg, "libre_host", ""):
        from crescent.translate.libre import LibreTranslator
        out.append(("libre", LibreTranslator(
            host=cfg.libre_host, api_key=getattr(cfg, "libre_api_key", ""))))

    # Local Ollama: include TranslateGemma if pulled, or configured ollama_model.
    try:
        import json as _json
        import urllib.request as _url
        with _url.urlopen(cfg.ollama_host.rstrip("/") + "/api/tags",
                          timeout=2) as r:
            tags = _json.loads(r.read().decode())
        names = [m.get("name", "") for m in tags.get("models", [])]
        tg = next((m for m in names if is_translategemma(m)), None)
        if tg:
            from crescent.translate.ollama import OllamaTranslateGemmaTranslator
            out.append(("translategemma",
                        OllamaTranslateGemmaTranslator(host=cfg.ollama_host, model=tg)))
        elif getattr(cfg, "ollama_model", "") and cfg.ollama_model in names:
            from crescent.translate.ollama import OllamaGenericTranslator
            out.append(("ollama",
                        OllamaGenericTranslator(
                            host=cfg.ollama_host, model=cfg.ollama_model)))
    except Exception:
        pass
    return out


def summarize_translation(rows: list[dict]) -> list[dict]:
    """Collapse per-(provider, pair) rows into one compact row per provider."""
    grouped: dict[str, list[dict]] = {}
    for r in rows:
        grouped.setdefault(r["provider"], []).append(r)

    summary: list[dict] = []
    for provider, prows in grouped.items():
        ok_hit = sum(r["ok_hit"] for r in prows)
        ok_total = sum(r["ok_total"] for r in prows)
        all_lat = [s["ms"] for r in prows for s in r["samples"] if "ms" in s]
        pair_scores = {
            PAIR_SHORT.get(r["pair"], r["pair"]): r["chrf"]
            for r in prows
        }
        all_chrf = [r["chrf"] for r in prows if r["chrf"] is not None]
        first_err = next(
            (s.get("error") for r in prows for s in r["samples"] if s.get("error")),
            None,
        )
        summary.append({
            "provider": provider,
            "ok": f"{ok_hit}/{ok_total}",
            "ok_hit": ok_hit,
            "ok_total": ok_total,
            "pairs": pair_scores,
            "avg_chrf": round(statistics.mean(all_chrf), 1) if all_chrf else None,
            "median_ms": round(statistics.median(all_lat)) if all_lat else None,
            "first_error": first_err,
        })
    return summary


def format_translation_summary(summary_rows: list[dict]) -> str:
    pair_cols = ["JP->EN", "EN->TR", "KO->EN"]
    lines = [
        "\n== Translation Summary (chrF 0-100, median ms) ==",
        f"  {'provider':14} {'ok':>7} "
        + " ".join(f"{c:>7}" for c in pair_cols)
        + f" {'avg':>6} {'median':>7}",
    ]
    for r in summary_rows:
        cols = []
        for c in pair_cols:
            val = r["pairs"].get(c)
            cols.append(f"{val:7.1f}" if val is not None else "      -")
        avg_s = f"{r['avg_chrf']:6.1f}" if r["avg_chrf"] is not None else "     -"
        ms_s = f"{r['median_ms']}ms" if r["median_ms"] is not None else "-"
        lines.append(
            f"  {r['provider']:14} {r['ok']:>7} "
            + " ".join(cols)
            + f" {avg_s} {ms_s:>7}"
        )
        if r["ok_hit"] == 0 and r["first_error"]:
            lines.append(f"      error: {r['first_error']}")
    return "\n".join(lines)


def run_translation(args, report: dict, *, provider_factory=_providers) -> None:
    rows: list[dict] = []
    providers = provider_factory()
    if getattr(args, "providers", ""):
        wanted = {p.strip().lower() for p in args.providers.split(",") if p.strip()}
        providers = [(n, p) for n, p in providers if n in wanted]

    for name, provider in providers:
        for src, dst, pairs in TRANSLATION_SETS:
            lat, chfs, ok, samples = [], [], 0, []
            cat_scores: dict[str, list[float]] = {}
            for category, text, ref in pairs:
                t0 = time.perf_counter()
                try:
                    out = provider.translate(text, src, dst)
                    ms = (time.perf_counter() - t0) * 1000.0
                    score = chrf(out.text, ref)
                    ok += 1
                    lat.append(ms)
                    chfs.append(score)
                    cat_scores.setdefault(category, []).append(score)
                    samples.append({
                        "category": category, "src": text, "got": out.text,
                        "ref": ref, "chrf": round(score, 1), "ms": round(ms),
                    })
                except Exception as e:
                    samples.append({
                        "category": category, "src": text,
                        "error": str(e)[:120],
                    })
            rows.append({
                "provider": name,
                "pair": f"{src}->{dst}",
                "ok": f"{ok}/{len(pairs)}",
                "ok_hit": ok,
                "ok_total": len(pairs),
                "chrf": round(statistics.mean(chfs), 1) if chfs else None,
                "ms": round(statistics.median(lat)) if lat else None,
                "by_category": {
                    k: round(statistics.mean(v), 1) for k, v in cat_scores.items()
                },
                "samples": samples,
            })

    summary_rows = summarize_translation(rows)
    report["translation_summary"] = summary_rows
    report["translation"] = rows
    print(format_translation_summary(summary_rows))

    if getattr(args, "verbose", False):
        print("\n-- Translation detail (by category) --")
        print(f"  {'provider':14} {'pair':8} {'dialogue':>8} {'idiom':>7} {'rpg_ui':>7} {'long':>7}")
        for r in rows:
            bc = r["by_category"]
            short = PAIR_SHORT.get(r["pair"], r["pair"])
            vals = [
                f"{bc[c]:6.1f}" if c in bc else "     -"
                for c in ("dialogue", "idiom", "rpg_ui", "long")
            ]
            print(f"  {r['provider']:14} {short:8} {vals[0]:>8} {vals[1]:>7} {vals[2]:>7} {vals[3]:>7}")


# -- entry --------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--suite", default="ocr,translate",
        help="comma-separated suites: ocr, pipeline, translate, all "
             "(default: ocr,translate)")
    ap.add_argument(
        "--models", nargs="+", default=list(DEFAULT_MODELS),
        help="rec models to benchmark, or 'all' "
             f"(default: {' '.join(DEFAULT_MODELS)})")
    ap.add_argument(
        "--sets", nargs="+", choices=list(LINE_SETS),
        default=list(LINE_SETS), help="language sets to benchmark")
    ap.add_argument(
        "--styles", nargs="+", choices=list(ALL_STYLES), default=None,
        help="OCR render styles to run (default: all clean + complex styles)")
    ap.add_argument(
        "--all-combinations", action="store_true",
        help="test every model against every language set, even unsupported scripts")
    ap.add_argument(
        "--runs", type=int, default=6,
        help="warm timing repetitions per model/set (default 6)")
    ap.add_argument(
        "--download", action="store_true",
        help="fetch missing preset models once (offline by default)")
    ap.add_argument(
        "--full-pipeline", action="store_true",
        help="include full-pipeline suite (detect -> crop -> OCR)")
    ap.add_argument(
        "--translate", action="store_true",
        help="include translation suite (hits the network)")
    ap.add_argument(
        "--no-translate", action="store_true",
        help="skip translation suite (fully offline)")
    ap.add_argument(
        "--providers", default="",
        help="comma-separated subset for translation "
             "(default: google,bing,mymemory,lingva + configured local/keyed)")
    ap.add_argument(
        "-v", "--verbose", action="store_true",
        help="print per-style OCR, per-category translation, and worst reads")
    ap.add_argument(
        "--json", default="",
        help="write the full report (incl. per-line reads) as JSON")
    return ap


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    suites = parse_suites(
        args.suite,
        full_pipeline=args.full_pipeline,
        translate=args.translate,
        no_translate=args.no_translate,
    )

    font = _find_cjk_font()
    if font is None and ("ocr" in suites or "pipeline" in suites):
        print("no CJK font found: lines render as glyph blocks; quality "
              "numbers will be meaningless (set CRESCENT_TEST_CJK_FONT)")
    report: dict = {"font": font, "runs": args.runs, "suites": sorted(suites)}

    if "ocr" in suites:
        run_ocr(args, font, report)
    if "pipeline" in suites:
        run_full_pipeline(args, font, report)
    if "translate" in suites:
        run_translation(args, report)

    if args.json:
        Path(args.json).write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8")
        print(f"\nreport written to {args.json}")


if __name__ == "__main__":
    main()
