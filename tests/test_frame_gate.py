from crescent.frame_gate import FrameGate


def test_static_frame_ocrs_once():
    g = FrameGate(stable_ticks=2)
    calls = sum(1 for _ in range(100) if g.offer("h1"))
    assert calls == 1, "static screen must not re-OCR"


def test_new_frame_needs_settle():
    g = FrameGate(stable_ticks=2)
    assert g.offer("a") is False  # first sighting
    assert g.offer("a") is False  # stable=1 < 2
    assert g.offer("a") is True   # stable=2 -> OCR
    assert g.offer("a") is False  # same frame again -> no OCR
    assert g.offer("b") is False  # new frame, not settled
    assert g.offer("b") is False
    assert g.offer("b") is True


def test_typewriter_frames_do_not_thrash():
    g = FrameGate(stable_ticks=2)
    for i in range(20):
        assert g.offer(f"t{i}") is False
    assert g.offer("done") is False
    assert g.offer("done") is False
    assert g.offer("done") is True


def test_burst_cost_is_bounded():
    g = FrameGate(stable_ticks=1)
    hashes = ["x"] * 50 + ["y"] * 50
    assert sum(1 for h in hashes if g.offer(h)) == 2


def test_reset_allows_reocr():
    g = FrameGate(stable_ticks=1)
    assert g.offer("z") is False
    assert g.offer("z") is True
    assert g.offer("z") is False
    g.reset()
    assert g.offer("z") is False
    assert g.offer("z") is True


# -- fuzzy mode ------------------------------

def _sig(value: int, side: int = 32) -> bytes:
    return bytes([value]) * (side * side)


def test_exact_mode_still_uses_hashes():
    g = FrameGate(stable_ticks=1)
    assert g.fuzzy is False
    assert g.offer("a") is False
    assert g.offer("a") is True
    assert g.offer("a") is False


def test_fuzzy_mode_tolerates_jitter_instead_of_ocr():
    # Luna rule: settled as soon as a frame matches the previous one.
    g = FrameGate(stable_ticks=1, stability_threshold=0.98,
                  consistency_threshold=0.97)
    assert g.fuzzy is True
    base = _sig(100)
    assert g.offer(base) is False        # first sighting
    assert g.offer(_sig(101)) is True    # settled, changed vs last OCR
    # Tiny jitter after OCR must not re-trigger a translate.
    for _ in range(10):
        assert g.offer(_sig(102)) is False


def test_fuzzy_mode_refires_on_real_change():
    g = FrameGate(stable_ticks=1, stability_threshold=0.98,
                  consistency_threshold=0.97)
    assert g.offer(_sig(10)) is False
    assert g.offer(_sig(10)) is True
    assert g.offer(_sig(10)) is False
    # A clearly different frame: settles on the next similar frame, then OCRs.
    assert g.offer(_sig(200)) is False
    assert g.offer(_sig(200)) is True
    assert g.offer(_sig(200)) is False


def test_fuzzy_typewriter_waits_for_settled_frame():
    g = FrameGate(stable_ticks=1, stability_threshold=0.98,
                  consistency_threshold=0.97)
    # Text appearing progressively: every frame differs a lot from the last.
    for value in range(0, 250, 40):
        assert g.offer(_sig(value)) is False
    assert g.offer(_sig(250)) is False  # new frame -> needs one more
    assert g.offer(_sig(250)) is True   # settled -> OCR exactly once
    assert g.offer(_sig(250)) is False


def test_fuzzy_dynamic_background_never_settles():
    # Above-threshold churn: never treated as settled -> no wasted OCR.
    g = FrameGate(stable_ticks=1, stability_threshold=0.99,
                  consistency_threshold=0.97)
    values = [0, 120, 10, 200, 40, 250, 90]
    assert not any(g.offer(_sig(v)) for v in values)


def test_signature_similarity_bounds():
    from crescent.frame_gate import signature_similarity
    assert signature_similarity(_sig(0), _sig(0)) == 1.0
    assert signature_similarity(_sig(0), _sig(255)) == 0.0
    assert 0.4 < signature_similarity(_sig(100), _sig(200)) < 0.7
    assert signature_similarity(b"", _sig(1)) == 0.0
    assert signature_similarity(b"ab", b"abc") == 0.0


def test_frame_signature_downscales_png():
    import io

    from PIL import Image

    from crescent.frame_gate import frame_signature

    buf = io.BytesIO()
    Image.new("RGBA", (400, 120), (10, 20, 30, 255)).save(buf, format="PNG")
    sig = frame_signature(buf.getvalue())
    assert sig is not None and len(sig) == 32 * 32
    assert frame_signature(b"not a png") is None


def test_gate_none_frame_is_a_noop():
    g = FrameGate(stable_ticks=1)
    assert g.offer(None) is False


def _gray_png(value: int) -> bytes:
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (20, 12), (value, value, value)).save(buf, format="PNG")
    return buf.getvalue()


def test_worker_image_update_gates_by_similarity(qapp):
    """PipelineWorker wires the fuzzy gate: static jitter skips, real change OCRs."""
    from crescent.config import Profile, Region
    from crescent.frame_gate import FrameGate
    from crescent.pipeline import CaptureResult, PipelineResult
    from crescent.ui.worker import PipelineWorker

    class Capture:
        def __init__(self):
            self.png = _gray_png(100)

        def grab_all(self, profile, frame=None):
            return [CaptureResult(self.png, "stub", 20, 12, 0)]

    class Pipeline:
        def __init__(self):
            self.runs = 0

        def run(self, png, context=None, **kwargs):
            self.runs += 1
            return PipelineResult(src="s", dst="d", provider="stub")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 20, 12))
    w.capture = Capture()
    w.pipeline = Pipeline()
    w._auto_mode = "analysis"
    w.gate = FrameGate(stable_ticks=1, stability_threshold=0.98,
                       consistency_threshold=0.97)
    results, skipped = [], []
    w.resultReady.connect(lambda rid, res: results.append(rid))
    w.skipped.connect(lambda rid: skipped.append(rid))

    def tick():
        w.process(1, None, [], False)

    tick()  # first sighting: no OCR yet
    tick()  # settled -> OCR
    assert len(results) == 1 and w.pipeline.runs == 1

    # Jitter around the same value must not re-OCR.
    for value in (101, 102, 100):
        w.capture.png = _gray_png(value)
        tick()
    assert len(results) == 1 and w.pipeline.runs == 1

    # A real text change OCRs again once settled.
    w.capture.png = _gray_png(220)
    tick()
    tick()
    assert len(results) == 2 and w.pipeline.runs == 2
    assert skipped, "static ticks must report skipped, not capture+OCR"


def test_worker_trigger_mode_waits_for_a_settled_frame(qapp):
    """Luna's trigger method: every non-forced dispatch is a settle poll;
    the frame OCRs only once consecutive frames are similar enough."""
    from crescent.config import Profile, Region
    from crescent.pipeline import CaptureResult, PipelineResult
    from crescent.ui.worker import PipelineWorker

    class Capture:
        def __init__(self):
            self.png = _gray_png(100)

        def grab_all(self, profile, frame=None):
            return [CaptureResult(self.png, "stub", 20, 12, 0)]

    class Pipeline:
        def __init__(self):
            self.runs = 0

        def run(self, png, context=None, **kwargs):
            self.runs += 1
            return PipelineResult(src="s", dst="d", provider="stub")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 20, 12))
    w.capture = Capture()
    w.pipeline = Pipeline()
    w._auto_mode = "trigger"
    w._trigger_threshold = 0.95
    results, skipped = [], []
    w.resultReady.connect(lambda rid, res: results.append(rid))
    w.skipped.connect(lambda rid: skipped.append(rid))

    def poll():
        w.process(1, None, [], False)

    poll()  # first sighting: record, no OCR
    assert results == [] and skipped == [1]

    # The frame is still changing: keep polling, never OCR. (SSIM is
    # brightness-tolerant, so the steps must be far apart to count as
    # unsettled — 120 vs 160 would score ~0.96 and settle immediately.)
    for value in (220, 60):
        w.capture.png = _gray_png(value)
        poll()
    assert results == [] and len(skipped) == 3

    # The next poll settles: exactly one OCR, memory cleared.
    poll()
    assert len(results) == 1 and w.pipeline.runs == 1
    assert w._trigger_last is None, "settled burst clears the settle memory"

    # A forced manual capture bypasses the settle wait entirely.
    w.process(2, None, [], True)
    assert len(results) == 2 and w.pipeline.runs == 2

    # A fresh burst starts over.
    w.resetTriggerState()
    poll()
    assert len(results) == 2 and len(skipped) == 4


def test_reset_translation_state_clears_the_frame_gate(qapp):
    """Pause/resume must not leave a static frame permanently deduped."""
    from crescent.frame_gate import FrameGate
    from crescent.ui.worker import PipelineWorker

    class Pipeline:
        _last = "old-line"

    w = PipelineWorker(wayland=True)
    w.gate = FrameGate()
    w.gate._last = "frame"
    w.gate._stable = 2
    w.gate._ocr = "frame"
    w.pipeline = Pipeline()
    w.resetTranslationState()
    assert w.gate._last is None
    assert w.gate._stable == 0
    assert w.gate._ocr is None
    assert w.pipeline._last is None


def test_worker_skips_pinned_source_without_a_frame(qapp):
    """A missing PipeWire buffer must not fall back to a desktop crop."""
    from crescent.config import Profile, Region
    from crescent.ui.worker import PipelineWorker

    class Pipeline:
        def run(self, *args, **kwargs):
            raise AssertionError("must not OCR a different source")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 20, 12))
    w.pipeline = Pipeline()
    skipped = []
    w.skipped.connect(skipped.append)
    w.process(3, {"frame": None, "source_type": "window",
                  "position": None, "required": True}, [], False)
    assert skipped == [3]


def test_configure_splits_gate_by_trigger_mode(qapp, monkeypatch):
    """image_update settles on a FrameGate; periodic keeps none."""
    from dataclasses import asdict

    import crescent.ui.worker as worker_mod
    from crescent.config import AppConfig, Profile, Region
    from crescent.ui.worker import PipelineWorker

    class StubPipeline:
        def __init__(self, cfg, profile):
            pass

        def warmup(self):
            return True

    monkeypatch.setattr(worker_mod, "TranslationPipeline", StubPipeline)

    prof = Profile(name="t", region=Region(0, 0, 20, 12))
    w = PipelineWorker(wayland=True)
    w.configure(asdict(AppConfig(ocr_auto_mode="periodic")), asdict(prof))
    assert w.gate is None
    assert w._last_periodic_hash is None

    w.configure(asdict(AppConfig(ocr_auto_mode="image_update")), asdict(prof))
    assert w.gate is not None and w.gate.fuzzy


def test_worker_periodic_mode_ocrs_every_real_change(qapp):
    """Periodic: a byte-identical repeat skips; any change OCRs that tick.

    Start translating must keep translating — the fuzzy gate used to swallow
    dialogue changes because a small text region's signature stays within
    the thresholds, so exactly one forced OCR ever ran.
    """
    from crescent.config import Profile, Region
    from crescent.pipeline import CaptureResult, PipelineResult
    from crescent.ui.worker import PipelineWorker

    class Capture:
        def __init__(self):
            self.png = _gray_png(100)

        def grab_all(self, profile, frame=None):
            return [CaptureResult(self.png, "stub", 20, 12, 0)]

    class Pipeline:
        def __init__(self):
            self.runs = 0

        def run(self, png, context=None, **kwargs):
            self.runs += 1
            return PipelineResult(src="s", dst="d", provider="stub")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 20, 12))
    w.capture = Capture()
    w.pipeline = Pipeline()
    w.gate = None  # periodic mode
    results, skipped = [], []
    w.resultReady.connect(lambda rid, res: results.append(rid))
    w.skipped.connect(skipped.append)

    def tick():
        w.process(1, None, [], False)

    tick()
    assert len(results) == 1 and w.pipeline.runs == 1, "first poll must OCR"

    tick()
    assert len(results) == 1 and w.pipeline.runs == 1, "identical frame skips"
    assert skipped, "the skipped tick must report skipped"

    # A changed frame OCRs again immediately — no settle wait, no threshold.
    w.capture.png = _gray_png(220)
    tick()
    assert len(results) == 2 and w.pipeline.runs == 2


def test_worker_periodic_retries_after_transient_error(qapp):
    from crescent.config import Profile, Region
    from crescent.pipeline import CaptureResult, PipelineResult
    from crescent.ui.worker import PipelineWorker

    class Capture:
        def grab_all(self, profile, frame=None):
            return [CaptureResult(_gray_png(100), "stub", 20, 12, 0)]

    class FlakyPipeline:
        def __init__(self):
            self.runs = 0

        def run(self, png, context=None, **kwargs):
            self.runs += 1
            if self.runs == 1:
                return PipelineResult(src="s", error="provider down")
            return PipelineResult(src="s", dst="d", provider="stub")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 20, 12))
    w.capture = Capture()
    w.pipeline = FlakyPipeline()
    w._auto_mode = "period"
    results, skipped = [], []
    w.resultReady.connect(lambda rid, res: results.append(res))
    w.skipped.connect(skipped.append)

    w.process(1, None, [], False)
    assert w.pipeline.runs == 1
    assert results[-1].error == "provider down"
    # A static frame after a failed translation must retry.
    w.process(2, None, [], False)
    assert w.pipeline.runs == 2
    assert results[-1].error == ""
    # Success commits the frame gate again.
    w.process(3, None, [], False)
    assert w.pipeline.runs == 2
    assert skipped == [3]


def test_worker_analysis_retries_after_transient_error(qapp):
    from crescent.config import Profile, Region
    from crescent.frame_gate import FrameGate
    from crescent.pipeline import CaptureResult, PipelineResult
    from crescent.ui.worker import PipelineWorker

    class Capture:
        def grab_all(self, profile, frame=None):
            return [CaptureResult(_gray_png(100), "stub", 20, 12, 0)]

    class FlakyPipeline:
        def __init__(self):
            self.runs = 0

        def run(self, png, context=None, **kwargs):
            self.runs += 1
            if self.runs == 1:
                return PipelineResult(src="s", error="All translators failed")
            return PipelineResult(src="s", dst="d", provider="stub")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 20, 12))
    w.capture = Capture()
    w.pipeline = FlakyPipeline()
    w._auto_mode = "analysis"
    w.gate = FrameGate(stable_ticks=1, stability_threshold=0.98,
                       consistency_threshold=0.97)
    results, skipped = [], []
    w.resultReady.connect(lambda rid, res: results.append(res))
    w.skipped.connect(skipped.append)

    w.process(1, None, [], False)  # first sighting settles the gate
    assert w.pipeline.runs == 0
    w.process(2, None, [], False)  # admitted frame fails
    assert w.pipeline.runs == 1 and results[-1].error
    w.process(3, None, [], False)  # same frame is retried
    assert w.pipeline.runs == 2 and results[-1].error == ""
    w.process(4, None, [], False)  # committed now; identical frame skips
    assert w.pipeline.runs == 2 and skipped[-1] == 4


def test_worker_retries_after_pipeline_exception(qapp):
    from crescent.config import Profile, Region
    from crescent.pipeline import CaptureResult, PipelineResult
    from crescent.ui.worker import PipelineWorker

    class Capture:
        def grab_all(self, profile, frame=None):
            return [CaptureResult(_gray_png(100), "stub", 20, 12, 0)]

    class RaisingPipeline:
        def __init__(self):
            self.runs = 0

        def run(self, png, context=None, **kwargs):
            self.runs += 1
            if self.runs == 1:
                raise RuntimeError("boom")
            return PipelineResult(src="s", dst="d", provider="stub")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 20, 12))
    w.capture = Capture()
    w.pipeline = RaisingPipeline()
    w._auto_mode = "period"
    failed, results = [], []
    w.failed.connect(lambda rid, msg: failed.append((rid, msg)))
    w.resultReady.connect(lambda rid, res: results.append(res))

    w.process(1, None, [], False)
    assert w.pipeline.runs == 1 and failed and "boom" in failed[-1][1]
    w.process(2, None, [], False)
    assert w.pipeline.runs == 2 and len(results) == 1
    w.process(3, None, [], False)
    assert w.pipeline.runs == 2


def test_reset_translation_state_clears_periodic_hash(qapp):
    """Start must re-OCR even a byte-identical static frame."""
    from crescent.ui.worker import PipelineWorker

    class Pipeline:
        _last = None

    w = PipelineWorker(wayland=True)
    w.gate = None
    w._last_periodic_hash = "abc"
    w.pipeline = Pipeline()
    w.resetTranslationState()
    assert w._last_periodic_hash is None


# -- Luna MSSIM metric ------------------------------------------------------

def _arr_png(value: int, noise: int = 0) -> bytes:
    import io

    from PIL import Image
    img = Image.new("L", (96, 96), value)
    if noise:
        px = img.load()
        for y in range(0, 96, 7):
            for x in range(0, 96, 7):
                px[x, y] = min(255, max(0, value + noise))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _checker_png(value: int) -> bytes:
    """Dense structural pattern: survives the downscale, unlike sparse dots."""
    import io

    from PIL import Image
    img = Image.new("L", (96, 96), value)
    px = img.load()
    for y in range(96):
        for x in range(96):
            if (x // 12 + y // 12) % 2:
                px[x, y] = min(255, value + 90)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_mssim_identical_frames_score_one():
    from crescent.frame_gate import frame_gray, mssim
    a = frame_gray(_arr_png(120))
    b = frame_gray(_arr_png(120))
    assert a is not None and b is not None
    assert mssim(a, b) == 1.0


def test_mssim_structural_change_scores_low():
    from crescent.frame_gate import frame_gray, mssim
    a = frame_gray(_arr_png(120))
    b = frame_gray(_checker_png(120))  # dense checker, same mean
    assert a is not None and b is not None
    assert mssim(a, b) < 0.5


def test_mssim_brightness_shift_is_tolerated():
    """SSIM measures structure: uniform brightness shifts stay 'settled'.

    Luna relies on this — fade transitions do not keep the trigger method
    waiting forever.
    """
    from crescent.frame_gate import frame_gray, mssim
    a = frame_gray(_arr_png(120))
    b = frame_gray(_arr_png(160))
    score = mssim(a, b)
    assert 0.9 < score <= 1.0


def test_frame_gray_garbage_returns_none():
    from crescent.frame_gate import frame_gray, frame_similarity
    assert frame_gray(b"not a png") is None
    assert frame_similarity(None, None) == 0.0
    assert frame_similarity("h1", "h1") == 1.0  # equality fallback
    assert frame_similarity(b"ab", b"abc") == 0.0


def test_frame_gate_accepts_luna_analysis_thresholds():
    """Arrays + Luna's numbers: settled-vs-previous > 0.5, changed-vs-last-OCR
    < 0.95."""
    from crescent.frame_gate import frame_gray
    g = FrameGate(stable_ticks=1, stability_threshold=0.5,
                  consistency_threshold=0.95)
    a = frame_gray(_arr_png(120))
    checker = frame_gray(_checker_png(120))
    assert a is not None and checker is not None
    assert g.offer(a) is False       # first sighting
    assert g.offer(a) is True        # settled, nothing OCR'd yet
    assert g.offer(a) is False       # same frame -> unchanged, skip
    assert g.offer(checker) is False  # big change: not settled yet
    assert g.offer(checker) is True    # settled and changed -> OCR


def _dialogue_box_png(text: str, bg: int = 24) -> bytes:
    """Synthetic Ace Attorney–sized dark dialogue box with white text."""
    import io

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (987, 197), (bg, bg, bg + 14))
    draw = ImageDraw.Draw(img)
    # Draw crisp white horizontal letter blocks in the upper-left text area,
    # mimicking short dialogue occupying only ~15% of the wide box.
    x = 40
    for ch in text:
        if ch == " ":
            x += 18
            continue
        h = 18 + (ord(ch) % 10)
        draw.rectangle([x, 42, x + 14, 42 + h], fill=(245, 245, 245))
        x += 20
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_analysis_detects_short_dialogue_change_in_wide_dark_box():
    """Short dialogue changing inside a wide 987x197 dark box must not be
    swallowed by global-mean SSIM dilution."""
    from crescent.frame_gate import frame_gray

    g = FrameGate(stable_ticks=1, stability_threshold=0.5, consistency_threshold=0.95)
    f1 = frame_gray(_dialogue_box_png("Hold it!"))
    f1_noisy = frame_gray(_dialogue_box_png("Hold it!", bg=26))  # mild video compression shift
    f2 = frame_gray(_dialogue_box_png("Take that! Wait."))
    assert f1 is not None and f1_noisy is not None and f2 is not None

    assert g.offer(f1) is False
    assert g.offer(f1) is True
    # Static dialogue with minor compression shift must NOT re-trigger.
    assert g.offer(f1_noisy) is False
    # New short line in the same wide dark box must settle and fire.
    assert g.offer(f2) is True or (g.offer(f2) is True)


def test_frame_gate_seed_prevents_duplicate_ocr_after_forced_start(qapp):
    """A forced first capture on Start seeds FrameGate so tick 2/3 skips
    instead of OCRing line 1 twice, while a new line still OCRs."""
    from crescent.config import Profile, Region
    from crescent.pipeline import CaptureResult, PipelineResult
    from crescent.ui.worker import PipelineWorker

    class Capture:
        def __init__(self):
            self.png = _dialogue_box_png("Line one")

        def grab_all(self, profile, frame=None):
            return [CaptureResult(self.png, "stub", 987, 197, 0)]

    class Pipeline:
        def __init__(self):
            self.runs = 0

        def run(self, png, context=None, **kwargs):
            self.runs += 1
            return PipelineResult(src=f"src-{self.runs}", dst=f"dst-{self.runs}", provider="stub")

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 987, 197))
    w.capture = Capture()
    w.pipeline = Pipeline()
    w._auto_mode = "analysis"
    w.gate = FrameGate(stable_ticks=1, stability_threshold=0.5, consistency_threshold=0.95)
    results, skipped = [], []
    w.resultReady.connect(lambda rid, res: results.append(rid))
    w.skipped.connect(skipped.append)

    # Start's forced capture translates line 1 and seeds the gate.
    w.process(1, None, [], True)
    assert len(results) == 1 and w.pipeline.runs == 1

    # Subsequent unforced polls on the same frame must skip.
    w.process(2, None, [], False)
    w.process(3, None, [], False)
    assert len(results) == 1 and w.pipeline.runs == 1
    assert skipped == [2, 3]

    # When line 2 appears, analysis mode settles and OCRs line 2 automatically.
    w.capture.png = _dialogue_box_png("Completely different dialogue text here!")
    w.process(4, None, [], False)
    w.process(5, None, [], False)
    assert len(results) == 2 and w.pipeline.runs == 2
