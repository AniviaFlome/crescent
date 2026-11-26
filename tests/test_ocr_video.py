"""Real-footage OCR integration test.

Downloads a ~11 minute no-commentary Ace Attorney gameplay clip once
and runs the real OCR pipeline over sampled frames. The clip is
gitignored; without it these tests skip unless ``CRESCENT_VIDEO_TEST=1``
asks for the one-time download. The nix sandbox has no network, so the
check stays offline-safe.

Format 18 (640x360 progressive) is used because YouTube serves the DASH
720p streams behind po-tokens here (HTTP 403); the frames are upscaled 2x
to screen-like resolution before OCR, which reads the textbox at 0.98+
confidence.
"""
from __future__ import annotations

import itertools
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.video

VIDEO_ID = "NbDjVY-lOlA"
VIDEO_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"
MEDIA_DIR = Path(__file__).resolve().parent / "fixtures" / "media"
VIDEO_PATH = MEDIA_DIR / "ace_attorney_ocr.mp4"

# ~24 samples spread across the 10:59 clip (skips the opening logos).
SAMPLE_TIMES = tuple(float(t) for t in range(15, 661, 27))
# 1 s grid for the settle metric: static textboxes are common, but any
# single window may catch a transition.
SETTLE_TIMES = tuple(float(t) for t in range(60, 620, 5))


def _video_or_skip() -> Path:
    """Return the fixture video, downloading it once when opted in."""
    if VIDEO_PATH.is_file() and VIDEO_PATH.stat().st_size > 1024:
        return VIDEO_PATH
    if os.environ.get("CRESCENT_VIDEO_TEST") != "1":
        pytest.skip(
            "video fixture missing — run with CRESCENT_VIDEO_TEST=1 once to "
            f"download it ({VIDEO_URL}); it is gitignored")
    tool = shutil.which("yt-dlp")
    if tool is None:
        pytest.skip("yt-dlp not installed — cannot download the OCR video")
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    out = MEDIA_DIR / "ace_attorney_ocr.%(ext)s"
    cmd = [tool, "--no-cache-dir", "--no-playlist", "-f", "18",
           "--no-part", "-o", str(out), VIDEO_URL]
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=900)
    except Exception as e:  # pragma: no cover - network/tool failure
        pytest.skip(f"video download failed: {e}")
    if proc.returncode != 0:  # pragma: no cover - network/tool failure
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        pytest.skip("video download failed: " + " | ".join(tail))
    for candidate in sorted(MEDIA_DIR.glob("ace_attorney_ocr.*")):
        if candidate.suffix in (".part", ".ytdl"):
            continue
        if candidate != VIDEO_PATH:
            candidate.replace(VIDEO_PATH)
        break
    if not VIDEO_PATH.is_file():
        pytest.skip("video download produced no file")
    return VIDEO_PATH


def _frames(times: tuple[float, ...]) -> list[bytes]:
    """Decode PNG frames at the given timestamps (BGR -> 2x upscale -> PNG)."""
    import cv2

    cap = cv2.VideoCapture(str(_video_or_skip()))
    if not cap.isOpened():  # pragma: no cover - corrupt/unsupported file
        pytest.skip("could not open the OCR video")
    out: list[bytes] = []
    try:
        for t in times:
            cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            h, w = frame.shape[:2]
            if w < 1280:
                frame = cv2.resize(frame, (w * 2, h * 2),
                                   interpolation=cv2.INTER_CUBIC)
            ok, buf = cv2.imencode(".png", frame)
            if ok:
                out.append(bytes(buf.tobytes()))
    finally:
        cap.release()
    return out


def _ocr():
    """A real OCR pipeline with the app's default engine settings."""
    from crescent.config import AppConfig, Profile, Region
    from crescent.pipeline import TranslationPipeline

    cfg = AppConfig(src_lang="English", dst_lang="Turkish",
                    auto_detect_lang=False, ocr_engine="rapid")
    profile = Profile(name="video", region=Region(0, 0, 1280, 720))
    return TranslationPipeline(cfg, profile)


class _StubChain:
    """Recording translator: no network, counts calls (Luna test parity)."""

    def __init__(self):
        self.calls: list[tuple] = []

    def translate(self, text, src="English", dst="Turkish", context=None):
        from crescent.translate.base import TranslateResult
        from crescent.translate.chain import ChainResult

        self.calls.append((text, src, dst))
        return ChainResult(TranslateResult("çeviri", "stub"), [])


def test_ocr_reads_real_gameplay_dialogue():
    """The real RapidOCR engine must read actual Ace Attorney frames."""
    pipe = _ocr()
    frames = _frames(SAMPLE_TIMES)
    assert len(frames) >= 20, f"frame sampling failed ({len(frames)})"

    texts: list[str] = []
    confs: list[float] = []
    for png in frames:
        res = pipe.ocr.run(png)
        text = (res.text or "").strip()
        if text:
            texts.append(text)
            confs.append(float(res.confidence or 0.0))

    with_text = len(texts)
    assert with_text >= 0.8 * len(frames), (
        f"only {with_text}/{len(frames)} frames yielded text")
    # Every sample is a different moment of real gameplay: nearly all lines
    # must differ (a repeated line would mean the sampler hit a stuck frame).
    unique = {t for t in texts}
    assert len(unique) >= 0.6 * len(texts), (
        f"only {len(unique)} unique lines from {len(texts)} frames")
    confs.sort()
    median = confs[len(confs) // 2]
    assert median >= 0.6, f"median OCR confidence {median:.2f}"

    blob = " ".join(texts).lower()
    assert re.search(
        r"phoenix|wright|attorney|court|evidence|objection|witness|"
        r"defense|prosecut|testimony|turnabout|ace", blob), \
        "no Ace Attorney vocabulary in the OCR output: " + blob[:200]


def test_pipeline_text_gate_on_real_frames():
    """Luna's ocr_text_diff gate holds on real footage: a repeated frame is
    skipped, a genuinely different one translates."""
    pipe = _ocr()
    chain = _StubChain()
    pipe.chain = chain
    first = _frames((300.0,))
    assert first, "frame sampling failed"
    png = first[0]

    r1 = pipe.run(png)
    assert not r1.skipped and not r1.error, r1.error
    assert len(chain.calls) == 1

    r2 = pipe.run(png)
    assert r2.skipped is True, "identical frame must hit the text gate"
    assert len(chain.calls) == 1

    # Find a sample whose OCR text is genuinely different, then translate.
    base = (r1.src or "").strip()
    candidates = _frames((600.0, 620.0, 640.0))
    assert candidates, "frame sampling failed"
    changed = None
    for png_later in candidates:
        probe = pipe.ocr.run(png_later)
        if (probe.text or "").strip() != base:
            changed = png_later
            break
    assert changed is not None, "no differing sample found"
    r3 = pipe.run(changed)
    assert not r3.skipped and not r3.error, r3.error
    assert len(chain.calls) == 2


def test_mssim_ranks_same_scene_higher():
    """Luna's metric on real frames: same-scene pairs beat distant pairs."""
    from crescent.frame_gate import frame_gray, mssim

    frames = _frames((300.0, 300.5, 600.0))
    assert len(frames) == 3, "frame sampling failed"
    base = frame_gray(frames[0])
    near = frame_gray(frames[1])
    far = frame_gray(frames[2])
    assert base is not None and near is not None and far is not None
    assert mssim(base, near) > mssim(base, far), (
        f"same-scene {mssim(base, near):.3f} must beat "
        f"far-apart {mssim(base, far):.3f}")


def test_trigger_settles_on_held_textbox():
    """The trigger settle threshold is reachable on a static textbox and
    never on a scene cut — checked across the whole clip."""
    from crescent.frame_gate import frame_gray, frame_similarity

    frames = _frames(SETTLE_TIMES)
    assert len(frames) >= 40, "frame sampling failed"
    grays = [frame_gray(p) for p in frames]
    pairs = [(a, b) for a, b in itertools.pairwise(grays)
             if a is not None and b is not None]
    assert pairs, "no decodable frame pairs"
    sims = [frame_similarity(a, b) for a, b in pairs]
    assert max(sims) >= 0.95, (
        f"no 1 s pair reached the settle threshold (max {max(sims):.3f})")

    cut = _frames((60.0, 600.0))
    assert len(cut) == 2, "frame sampling failed"
    cut_sim = frame_similarity(frame_gray(cut[0]), frame_gray(cut[1]))
    assert cut_sim < 0.95, f"scene cut scored as settled ({cut_sim:.3f})"


def test_analysis_mode_auto_translates_multiple_ace_attorney_lines(qapp):
    """End-to-end continuous auto-OCR on real Ace Attorney footage:
    default analysis mode must translate multiple sequential dialogue boxes
    after Start without stalling on line 1."""
    import io

    from PIL import Image

    from crescent.config import AppConfig, Profile, Region
    from crescent.frame_gate import FrameGate
    from crescent.pipeline import CaptureResult
    from crescent.ui.worker import PipelineWorker

    # Sample pairs of frames 0.25s apart across 10 dialogue moments so each
    # line has time to settle, cropped to the lower Ace Attorney textbox band.
    moments = (90.0, 140.0, 190.0, 240.0, 300.0, 360.0, 420.0, 480.0, 540.0, 600.0)
    timestamps = tuple(t for m in moments for t in (m, m + 0.25, m + 0.5))
    raw_frames = _frames(timestamps)
    assert len(raw_frames) >= 24, f"frame sampling failed ({len(raw_frames)})"

    def crop_textbox(png: bytes) -> bytes:
        with Image.open(io.BytesIO(png)) as img:
            w, h = img.size
            box = img.crop((int(w * 0.05), int(h * 0.65), int(w * 0.95), int(h * 0.98)))
            buf = io.BytesIO()
            box.save(buf, format="PNG", compress_level=0)
            return buf.getvalue()

    cropped = [crop_textbox(p) for p in raw_frames]

    class VideoCapture:
        def __init__(self):
            self.current = cropped[0]

        def grab_all(self, profile, frame=None):
            return [CaptureResult(self.current, "video", 1152, 238, 0)]

    cfg = AppConfig(src_lang="English", dst_lang="Turkish",
                    auto_detect_lang=False, ocr_engine="rapid")
    assert cfg.ocr_auto_mode == "analysis"
    prof = Profile(name="aa-video", region=Region(64, 468, 1152, 238))
    pipe = _ocr()
    chain = _StubChain()
    pipe.chain = chain

    w = PipelineWorker(wayland=True)
    w.cfg = cfg
    w.profile = prof
    w.capture = VideoCapture()
    w.pipeline = pipe
    w._auto_mode = cfg.auto_mode_for(prof)
    w.gate = FrameGate(
        stable_ticks=1,
        stability_threshold=cfg.stability_for(prof),
        consistency_threshold=cfg.consistency_for(prof),
    )

    emitted = []
    skipped = []
    w.resultReady.connect(lambda rid, res: emitted.append(res))
    w.skipped.connect(skipped.append)

    # Initial Start capture (forced) + repeated static frames (must skip).
    w.process(1, None, [], True)
    w.process(2, None, [], False)
    w.process(3, None, [], False)
    first_count = len(chain.calls)

    # Stream the remaining Ace Attorney gameplay frames under normal unforced polling.
    for idx, frame_png in enumerate(cropped[1:], start=4):
        w.capture.current = frame_png
        w.process(idx, None, [], False)

    unique_lines = {src.strip() for src, _, _ in chain.calls if src.strip()}
    assert len(unique_lines) >= 4, (
        f"analysis mode translated too few Ace Attorney lines ({len(unique_lines)}): {unique_lines}"
    )
    assert len(chain.calls) > first_count, "must keep translating after the initial Start line"
    assert skipped, "static frames must still be skipped by FrameGate"
