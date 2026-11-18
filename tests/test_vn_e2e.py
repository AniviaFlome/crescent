"""End-to-end VN-style scene tests: render frames, run the real pipeline.

Crescent exists to read game textboxes, so these tests render visual-novel
frames with PIL (background gradient, character sprite, nameplate, dark
lower-third textbox with JP text) and drive the real capture/region/gate/
pipeline code with them.

Two layers keep CI deterministic while still exercising reality:

* Always-on tests script the OCR stage (frame bytes -> the line drawn in
  them) and stub the translator chain, so pipeline behavior — region
  picking, reuse gate, frame gate, multi-region join, timing accounting —
  is pinned without network or model inference.
* Gated fixtures run the *real* RapidOCR engine on a Japanese frame (the
  auto v5 multilingual rec, falling back to the bundled model offline),
  an English frame (the english preset rec, likewise), and a Korean
  frame (the korean preset — the only model in the family that reads
  hangul), checking text quality, latency budgets, and the overlay
  payload. The English one also pins the EN -> Turkish translation
  wiring. All need a CJK font
  to render with: ``CRESCENT_TEST_CJK_FONT`` (set by the nix check env),
  then ``fc-match`` / ``fc-list``, then common system paths. Skips when
  neither font nor rapidocr is available.
"""
import io
import json
import os
import re
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from crescent.capture.region import RegionSelector, detect_textbox
from crescent.config import AppConfig, Profile, Region
from crescent.frame_gate import FrameGate, frame_signature
from crescent.ocr.pipeline import OcrResult
from crescent.pipeline import CaptureService, TranslationPipeline, _image_size
from crescent.textutils import text_similarity
from crescent.translate.base import TranslateResult
from crescent.translate.chain import ChainResult, TranslationAttempt
from crescent.ui.overlay_layer import LayerOverlay

W, H = 1280, 720
TEXTBOX = (80, 560, 1120, 120)   # x, y, w, h of the dark plate
NAMEPLATE = (80, 512, 240, 48)   # attached directly above the textbox
LINE1 = "今日はとても良い天気ですね。"
LINE2 = "ご飯を食べに行きましょう。"
NAME = "アリス"
EN_LINE = "It's a beautiful day today, isn't it?"
TR_LINE = "Bugün hava çok güzel, değil mi?"
KO_LINE = "소녀는 조용히 미소 지었다."

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _font(path: str | None, size: int):
    if path is None:
        return None
    key = (path, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


def _vn_frame(text: str = "", *, font_path: str | None = None,
              reveal: int | None = None, splash: bool = False,
              name: str = NAME) -> bytes:
    """Render a VN frame: art, sprite, nameplate, dark textbox with text.

    ``reveal=N`` draws only the first N characters (typewriter reveal);
    without a font the same number of synthetic glyph blocks is drawn so
    reveal frames still differ byte-for-byte. ``splash=True`` draws no
    textbox at all (title screen / event CG).
    """
    t = text if reveal is None else text[:reveal]
    # Vertical-gradient "sky" background (all pixels stay above the
    # detect_textbox darkness threshold so only plates are detected).
    rows = np.linspace(0.0, 1.0, H)[:, None, None]
    top = np.array([70, 90, 130], dtype=np.float64)
    bottom = np.array([185, 200, 220], dtype=np.float64)
    arr = np.broadcast_to((1 - rows) * top + rows * bottom, (H, W, 3))
    img = Image.fromarray(np.round(arr).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img)
    # Character sprite: bright silhouette in the upper half (a distractor
    # that region detection must ignore).
    draw.ellipse((430, 150, 850, 540), fill=(196, 148, 160),
                 outline=(120, 90, 100), width=6)
    draw.ellipse((560, 110, 720, 240), fill=(220, 170, 180))
    # Bright window/light block, VN-room style (upper half only).
    draw.rectangle((60, 60, 300, 260), fill=(225, 232, 240),
                   outline=(140, 150, 160), width=4)
    if not splash:
        # Nameplate touches the textbox, exactly like a real VN plate.
        # Region tuples are (x, y, w, h); ImageDraw wants corners.
        nx, ny, nw, nh = NAMEPLATE
        draw.rectangle((nx, ny, nx + nw, ny + nh), fill=(24, 26, 34))
        tx, ty, tw, th = TEXTBOX
        draw.rectangle((tx, ty, tx + tw, ty + th), fill=(16, 18, 24))
        font = _font(font_path, 28)
        if font is not None:
            draw.text((NAMEPLATE[0] + 24, NAMEPLATE[1] + 8), name,
                      font=font, fill=(240, 240, 235))
        if t:
            font = _font(font_path, 40)
            if font is not None:
                draw.text((TEXTBOX[0] + 40, TEXTBOX[1] + 36), t,
                          font=font, fill=(240, 240, 235))
            else:  # font-less fallback: one glyph block per character
                for i in range(len(t)):
                    gx = TEXTBOX[0] + 40 + i * 40
                    draw.rectangle((gx, TEXTBOX[1] + 36, gx + 24,
                                    TEXTBOX[1] + 64), fill=(240, 240, 235))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _bgrx(png: bytes) -> tuple[bytes, int, int]:
    """PNG -> tightly packed BGRx raw frame, as the portal delivers it."""
    with Image.open(io.BytesIO(png)) as img:
        rgb = img.convert("RGB")
        w, h = rgb.size
        bgr = np.asarray(rgb)[:, :, ::-1]
        bgrx = np.dstack([bgr, np.full((h, w), 255, np.uint8)])
        return np.ascontiguousarray(bgrx).tobytes(), w, h


def _window_envelope(png: bytes) -> dict:
    """Pinned-window portal frame envelope (window-local region coords)."""
    return {"frame": _bgrx(png), "source_type": "window"}


# -- scripted OCR + stub chain ----------------------------------------------

class ScriptedOcr:
    """OCR stand-in: exact frame bytes -> the line that was drawn in them.

    Registration can be overwritten (last wins) to simulate OCR jitter
    reading the same static frame slightly differently.
    """

    def __init__(self, delay: float = 0.0):
        self.script: dict[bytes, str] = {}
        self.delay = delay

    def register(self, png: bytes, text: str) -> None:
        self.script[png] = text

    def run(self, png: bytes) -> OcrResult:
        time.sleep(self.delay)
        text = self.script.get(png, "")
        lines = [text] if text else []
        boxes = [(0.0, 0.0, 100.0, 40.0)] if text else []
        stages = {"det": 1.0, "rec": 2.0} if text else {}
        return OcrResult(lines, text, "scripted", boxes, 0.9, stages)


class FakeChain:
    """Recording TranslatorChain stub: no network, counts every call."""

    def __init__(self, dst: str = "stub translation", provider: str = "stub",
                 mapping: dict[str, str] | None = None, delay: float = 0.0):
        self.dst = dst
        self.provider = provider
        self.mapping = mapping or {}
        self.delay = delay
        self.calls: list[tuple] = []

    def translate(self, text, src="Japanese", dst="English", context=None):
        time.sleep(self.delay)
        self.calls.append((text, src, dst, list(context or [])))
        out = self.mapping.get(text, self.dst)
        attempt = TranslationAttempt(self.provider, True, 1)
        return ChainResult(TranslateResult(out, self.provider), [],
                           [attempt], total_ms=1)


def _profile(**kwargs) -> Profile:
    return Profile(name="vn", region=Region(*TEXTBOX), **kwargs)


# -- CJK font discovery ------------------------------------------------------

def _candidate_fonts() -> list[Path]:
    out: list[Path] = []
    env = os.environ.get("CRESCENT_TEST_CJK_FONT")
    if env:
        p = Path(env)
        out.extend(sorted(p.glob("*")) if p.is_dir() else [p])
    try:
        hit = subprocess.run(
            ["fc-match", "-f", "%{file}", "Noto Sans CJK JP"],
            capture_output=True, text=True, timeout=10).stdout.strip()
        if hit:
            out.append(Path(hit))
    except Exception:
        pass
    try:
        listing = subprocess.run(["fc-list", ":lang=ja", "file"],
                                 capture_output=True, text=True,
                                 timeout=10).stdout
        for line in listing.splitlines()[:12]:
            p = line.strip().rstrip(":")
            if p:
                out.append(Path(p))
    except Exception:
        pass
    out.extend(Path("/usr/share/fonts/opentype/noto").glob("*[Cc][Jj][Kk]*"))
    out.extend(Path.home().glob(".fonts/*.tt?"))
    seen: set[Path] = set()
    uniq: list[Path] = []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def _find_cjk_font() -> str | None:
    """First candidate that actually loads and has CJK glyph metrics."""
    for p in _candidate_fonts():
        try:
            font = ImageFont.truetype(str(p), 40)
            left, _top, right, _bottom = font.getbbox("今日は")
            if right - left > 4:
                return str(p)
        except Exception:
            continue
    return None


@pytest.fixture(scope="module")
def vn_font():
    return _find_cjk_font()


@pytest.fixture(scope="module")
def vn_font_required(vn_font):
    if vn_font is None:
        pytest.skip("no CJK font available to render VN frames")
    return vn_font


# -- region picking ----------------------------------------------------------

def test_vn_region_detect_finds_textbox(vn_font):
    """detect_textbox picks the plate despite sprite/nameplate/window art."""
    full = _vn_frame(LINE1, font_path=vn_font)
    box = detect_textbox(full)
    assert box is not None, "VN textbox should be detected"
    x, y, w, h = box
    assert x < 160 and x + w > 1000, f"expected wide plate around x=80, got {box}"
    assert y < 680 and y + h > 560, f"box must overlap the plate band, got {box}"
    assert 60 <= h <= 300
    crop = RegionSelector(*box).crop_png(full)
    assert _image_size(crop) == (w, h)


def test_vn_portal_crop_lands_in_textbox():
    """CaptureService.detect + grab on a pinned-window frame envelope."""
    full = _vn_frame(LINE1)
    envelope = _window_envelope(full)
    service = CaptureService(wayland=True)
    detected = service.detect(Profile(name="vn", region=Region(0, 0, W, H)),
                              envelope)
    assert detected is not None
    profile = Profile(name="vn", region=Region(*detected))
    cap = service.grab(profile, envelope)
    assert cap is not None
    assert cap.backend == "portal"
    assert _image_size(cap.png) == detected[2:]


# -- pipeline click-through ---------------------------------------------------

def test_vn_clickthrough_translate_and_reuse(vn_font):
    """Line -> translate; OCR jitter on a static box -> reuse; new line -> translate."""
    cfg = AppConfig(auto_detect_lang=False)
    ocr = ScriptedOcr()
    chain = FakeChain(mapping={LINE1: "Nice weather today.",
                               LINE2: "Let's go eat."})
    pipe = TranslationPipeline(cfg, _profile(), ocr=ocr, chain=chain)
    # Frames as the GUI would capture them: the textbox crop.
    f1 = RegionSelector(*TEXTBOX).crop_png(_vn_frame(LINE1, font_path=vn_font))
    f2 = RegionSelector(*TEXTBOX).crop_png(_vn_frame(LINE2, font_path=vn_font))
    ocr.register(f1, LINE1)
    ocr.register(f2, LINE2)

    r1 = pipe.run(f1)
    assert r1.src == LINE1
    assert r1.dst == "Nice weather today."
    assert r1.provider == "stub"
    assert r1.reused is False and r1.skipped is False
    assert chain.calls == [(LINE1, "Japanese", "English", [])]

    # OCR misreads one character of the same static textbox: the
    # similarity gate must carry the old translation over, no network.
    ocr.register(f1, LINE1.replace("良", "し"))
    r2 = pipe.run(f1)
    assert r2.reused is True
    assert r2.dst == "Nice weather today."
    assert len(chain.calls) == 1
    assert r2.timings["translate"] == 0

    r3 = pipe.run(f2)
    assert r3.reused is False
    assert r3.src == LINE2 and r3.dst == "Let's go eat."
    assert len(chain.calls) == 2


def test_vn_english_line_translates_to_turkish(vn_font):
    """English VN line: the chain is called as English -> Turkish."""
    cfg = AppConfig(src_lang="English", dst_lang="Turkish",
                    auto_detect_lang=False)
    ocr = ScriptedOcr()
    chain = FakeChain(mapping={EN_LINE: TR_LINE})
    pipe = TranslationPipeline(cfg, _profile(), ocr=ocr, chain=chain)
    frame = RegionSelector(*TEXTBOX).crop_png(
        _vn_frame(EN_LINE, font_path=vn_font, name="Alice"))
    ocr.register(frame, EN_LINE)
    result = pipe.run(frame)
    assert result.src == EN_LINE
    assert result.dst == TR_LINE
    assert result.provider == "stub"
    assert chain.calls == [(EN_LINE, "English", "Turkish", [])]


def test_vn_korean_line_wiring(vn_font):
    """Korean VN line: auto picks the korean preset, chain sees Korean."""
    cfg = AppConfig(src_lang="Korean", dst_lang="English",
                    auto_detect_lang=False)
    ocr = ScriptedOcr()
    chain = FakeChain(mapping={KO_LINE: "The girl smiled quietly."})
    pipe = TranslationPipeline(cfg, _profile(), ocr=ocr, chain=chain)
    frame = RegionSelector(*TEXTBOX).crop_png(
        _vn_frame(KO_LINE, font_path=vn_font, name="소녀"))
    ocr.register(frame, KO_LINE)
    result = pipe.run(frame)
    assert result.src == KO_LINE
    assert result.dst == "The girl smiled quietly."
    assert chain.calls == [(KO_LINE, "Korean", "English", [])]


def test_vn_blank_splash_skips(vn_font):
    """A splash frame has no textbox: no region, no text, no translate."""
    splash = _vn_frame(splash=True)
    assert detect_textbox(splash) is None
    ocr = ScriptedOcr()
    chain = FakeChain(dst="should never happen")
    pipe = TranslationPipeline(AppConfig(auto_detect_lang=False),
                               _profile(), ocr=ocr, chain=chain)
    result = pipe.run(splash)
    assert result.skipped is True
    assert result.dst == "" and result.error == ""
    assert chain.calls == []
    assert "translate" not in result.timings
    assert "total" in result.timings


# -- frame gate: typewriter "video" -------------------------------------------

def test_vn_frame_gate_typewriter(vn_font):
    """Reveal frames never OCR; a settled frame fires once per line."""
    gate = FrameGate(stable_ticks=2)
    ocr_runs = 0
    for n in range(2, len(LINE1), 2):
        png = _vn_frame(LINE1, font_path=vn_font, reveal=n)
        assert gate.offer(frame_signature(png)) is False
        ocr_runs += gate.offer(frame_signature(png))
    # Frame settles: first tick is a new sighting, then two stable ticks
    # are required before the gate lets it through (stable_ticks=2).
    final = frame_signature(_vn_frame(LINE1, font_path=vn_font))
    assert gate.offer(final) is False
    assert gate.offer(final) is False
    assert gate.offer(final) is True
    ocr_runs += 1
    assert gate.offer(final) is False  # never the same frame twice
    assert gate.offer(final) is False
    for n in range(2, len(LINE2), 2):
        assert gate.offer(frame_signature(
            _vn_frame(LINE2, font_path=vn_font, reveal=n))) is False
    final2 = frame_signature(_vn_frame(LINE2, font_path=vn_font))
    assert gate.offer(final2) is False
    assert gate.offer(final2) is False
    assert gate.offer(final2) is True
    ocr_runs += 1
    assert ocr_runs == 2, "typewriter sequence must OCR exactly twice"


# -- multi-region --------------------------------------------------------------

def test_vn_multi_region_join(vn_font):
    """Main textbox + nameplate extra region: grab_all + run_all join."""
    full = _vn_frame(LINE1, font_path=vn_font)
    envelope = _window_envelope(full)
    profile = Profile(
        name="vn", region=Region(*TEXTBOX),
        extra_regions=[{"x": NAMEPLATE[0], "y": NAMEPLATE[1],
                        "w": NAMEPLATE[2], "h": NAMEPLATE[3]}])
    caps = CaptureService(wayland=True).grab_all(profile, envelope)
    assert len(caps) == 2
    assert all(c.backend == "portal" for c in caps)
    assert _image_size(caps[0].png) == TEXTBOX[2:]
    assert _image_size(caps[1].png) == NAMEPLATE[2:]

    ocr = ScriptedOcr()
    ocr.register(caps[0].png, LINE1)
    ocr.register(caps[1].png, NAME)
    chain = FakeChain(mapping={LINE1: "Nice weather today.",
                               NAME: "Alice"})
    pipe = TranslationPipeline(AppConfig(auto_detect_lang=False),
                               profile, ocr=ocr, chain=chain)
    result = pipe.run_all([c.png for c in caps])
    assert result.skipped is False
    assert result.src == f"{LINE1}\n{NAME}"
    assert result.dst == "Nice weather today.\nAlice"
    assert result.provider == "stub"
    assert len(chain.calls) == 2
    assert result.png == caps[0].png
    assert "total" in result.timings


# -- timing / latency ----------------------------------------------------------

def test_vn_timing_stages_and_monotonic(vn_font):
    """Stage callbacks, self-reported timings, and zero wait on reuse."""
    ocr = ScriptedOcr(delay=0.03)
    chain = FakeChain(mapping={LINE1: "Nice weather today."}, delay=0.04)
    pipe = TranslationPipeline(AppConfig(auto_detect_lang=False),
                               _profile(), ocr=ocr, chain=chain)
    png = _vn_frame(LINE1, font_path=vn_font)
    ocr.register(png, LINE1)

    stages: list[str] = []
    result = pipe.run(png, capture_ms=7, on_stage=stages.append)
    assert stages == ["ocr", "translate"]
    t = result.timings
    assert {"capture", "ocr", "translate", "total",
            "ocr_det", "ocr_rec"} <= set(t)
    assert t["capture"] == 7
    # Floors under the injected sleeps: the pipeline must actually wait
    # for the OCR and translate stages it reports on.
    assert t["ocr"] >= 25, f"ocr stage {t['ocr']}ms should cover the OCR wait"
    assert t["translate"] >= 35, f"translate {t['translate']}ms should cover the chain wait"
    assert t["total"] >= t["ocr"] + t["translate"]

    reused = pipe.run(png)
    assert reused.reused is True
    assert reused.timings["translate"] == 0


def test_vn_capture_crop_latency():
    """Portal crop of a 1280x720 frame stays far below one poll interval.

    This is the regression class _crop_bgrx exists for: the old path
    re-encoded the whole frame to PNG per capture (hundreds of ms).
    """
    full = _vn_frame(LINE1)
    envelope = _window_envelope(full)
    service = CaptureService(wayland=True)
    cap = service.grab(_profile(), envelope)
    assert cap is not None and cap.backend == "portal"
    assert 0 <= cap.ms < 1500, f"portal crop took {cap.ms}ms (budget 1500ms)"
    assert _image_size(cap.png) == TEXTBOX[2:]


# -- real RapidOCR (gated on font + engine) -----------------------------------

@pytest.fixture(scope="module")
def real_vn_pipeline(vn_font_required):
    """Detect -> portal crop -> real OCR -> stub chain, on one VN frame."""
    pytest.importorskip("rapidocr_onnxruntime")
    full = _vn_frame(LINE1, font_path=vn_font_required)
    envelope = _window_envelope(full)
    service = CaptureService(wayland=True)
    detected = service.detect(Profile(name="vn", region=Region(0, 0, W, H)),
                              envelope)
    assert detected is not None, "textbox not detected in rendered VN frame"
    profile = Profile(name="vn", region=Region(*detected))
    cap = service.grab(profile, envelope)
    assert cap is not None and cap.backend == "portal"
    chain = FakeChain(dst="Nice weather today.")
    pipe = TranslationPipeline(AppConfig(auto_detect_lang=False),
                               profile, chain=chain)
    result = pipe.run(cap.png)
    return result, chain


def _kanji(text: str) -> list[str]:
    return [c for c in text if "\u4e00" <= c <= "\u9fff"]


def _letters(text: str) -> str:
    return re.sub(r"[^A-Za-z]", "", text)


def test_real_ocr_reads_vn_textbox(real_vn_pipeline):
    result, chain = real_vn_pipeline
    assert result.error == ""
    assert result.ocr_engine.startswith("rapid")
    # Auto src-language selection downloads the multilingual PP-OCRv5 rec
    # for Japanese, which reads the whole line including kana; offline (no
    # network at first run) it falls back to the bundled ch_PP-OCRv4 rec,
    # which reads only the kanji skeleton. Pin what both paths guarantee:
    # a non-empty, confident read covering at least half of the line's
    # kanji — the v5 path covers all of them.
    assert len(result.src.strip()) >= 3, f"OCR read {result.src!r}"
    kanji = _kanji(LINE1)
    hits = sum(1 for c in kanji if c in result.src)
    assert hits >= len(kanji) // 2, \
        f"OCR read {result.src!r}: only {hits}/{len(kanji)} kanji from {LINE1!r}"
    assert result.confidence > 0.5
    assert result.dst == "Nice weather today."
    assert result.provider == "stub"
    assert chain.calls[0][0] == result.src
    assert chain.calls[0][1] == "Japanese"
    assert result.boxes, "line boxes should map back to capture coords"


def test_real_ocr_latency_budget(real_vn_pipeline):
    result, _chain = real_vn_pipeline
    t = result.timings
    assert {"ocr", "ocr_preprocess", "ocr_det", "ocr_rec", "total"} <= set(t)
    assert t["ocr"] < 15000, f"OCR took {t['ocr']}ms (budget 15000ms)"
    assert t["total"] >= t["ocr"]


def test_real_ocr_feeds_overlay_payload(real_vn_pipeline, monkeypatch):
    result, _chain = real_vn_pipeline
    overlay = LayerOverlay()
    sent = []
    monkeypatch.setattr(overlay, "_send", sent.append)
    overlay.show_text(result.src, result.dst, result.provider)
    message = sent[-1]
    assert message["src"] == result.src
    assert message["dst"] == "Nice weather today."
    assert message["provider"] == "stub"
    assert message["hide"] is False
    # Wire format is JSON lines: the payload must round-trip.
    json.loads(json.dumps(message, ensure_ascii=False))


@pytest.fixture(scope="module")
def real_vn_english_pipeline(vn_font_required):
    """English VN frame: detect -> crop -> real OCR (english preset rec)
    -> stub chain translating English to Turkish."""
    pytest.importorskip("rapidocr_onnxruntime")
    full = _vn_frame(EN_LINE, font_path=vn_font_required, name="Alice")
    envelope = _window_envelope(full)
    service = CaptureService(wayland=True)
    detected = service.detect(Profile(name="vn", region=Region(0, 0, W, H)),
                              envelope)
    assert detected is not None, "textbox not detected in English VN frame"
    profile = Profile(name="vn", region=Region(*detected))
    cap = service.grab(profile, envelope)
    assert cap is not None and cap.backend == "portal"
    chain = FakeChain(dst=TR_LINE)
    cfg = AppConfig(src_lang="English", dst_lang="Turkish",
                    auto_detect_lang=False)
    pipe = TranslationPipeline(cfg, profile, chain=chain)
    result = pipe.run(cap.png)
    return result, chain


def test_real_ocr_english_line_to_turkish(real_vn_english_pipeline):
    result, chain = real_vn_english_pipeline
    assert result.error == ""
    assert result.ocr_engine.startswith("rapid")
    # Letters survive on both the english preset (spaced read) and the
    # offline bundled fallback; the nameplate adds an "Alice" line to the
    # crop, which the letters-only comparison tolerates.
    assert text_similarity(_letters(result.src), _letters(EN_LINE)) >= 0.8, \
        f"OCR read {result.src!r} instead of {EN_LINE!r}"
    # Decoding word spaces is the english preset's whole purpose; the
    # bundled fallback has no space class, so spaces are best-effort there.
    if result.ocr_engine == "rapid-en":
        assert " " in result.src, \
            f"english preset lost word spaces: {result.src!r}"
    assert result.confidence > 0.5
    assert result.dst == TR_LINE
    assert result.provider == "stub"
    # The chain was called with exactly what OCR produced, as EN -> TR.
    assert chain.calls[0][0] == result.src
    assert chain.calls[0][1] == "English"
    assert chain.calls[0][2] == "Turkish"
    assert result.boxes, "line boxes should map back to capture coords"
    assert result.timings["ocr"] < 15000, \
        f"OCR took {result.timings['ocr']}ms (budget 15000ms)"


@pytest.fixture(scope="module")
def real_vn_korean_pipeline(vn_font_required):
    """Korean VN frame: auto korean preset -> real OCR -> stub chain."""
    pytest.importorskip("rapidocr_onnxruntime")
    full = _vn_frame(KO_LINE, font_path=vn_font_required, name="소녀")
    envelope = _window_envelope(full)
    service = CaptureService(wayland=True)
    detected = service.detect(Profile(name="vn", region=Region(0, 0, W, H)),
                              envelope)
    assert detected is not None, "textbox not detected in Korean VN frame"
    profile = Profile(name="vn", region=Region(*detected))
    cap = service.grab(profile, envelope)
    assert cap is not None and cap.backend == "portal"
    chain = FakeChain(dst="The girl smiled quietly.")
    cfg = AppConfig(src_lang="Korean", dst_lang="English",
                    auto_detect_lang=False)
    pipe = TranslationPipeline(cfg, profile, chain=chain)
    result = pipe.run(cap.png)
    return result, chain


def test_real_ocr_korean_line(real_vn_korean_pipeline):
    result, chain = real_vn_korean_pipeline
    assert result.error == ""
    assert chain.calls[0][1] == "Korean"
    assert chain.calls[0][2] == "English"
    if result.ocr_engine == "rapid-korean":
        # The dedicated hangul model reads the line (measured 0.959
        # char-sim across VN lines); pin a single-line floor.
        assert text_similarity(result.src, KO_LINE) >= 0.85, \
            f"korean preset read {result.src!r}"
        assert result.dst == "The girl smiled quietly."
    else:
        # Offline first run falls back to the bundled ch model, which has
        # no hangul at all: the pipeline must degrade gracefully, not read
        # garbage or crash — the quality floor is pinned on the engine
        # that actually ships it.
        assert result.ocr_engine.startswith("rapid")
        assert result.src == "" or text_similarity(result.src, KO_LINE) < 0.85
