"""Concrete regression tests for fast capture, warm pipeline, multi-region gate, and history."""
import io
from types import SimpleNamespace as NS

from PIL import Image


def test_grim_streams_uncompressed_stdout_without_tempfiles(monkeypatch):
    from crescent.capture import fallback as fb
    from crescent.pipeline import CaptureService

    monkeypatch.setattr(fb.shutil, "which", lambda _n: "/usr/bin/grim")
    monkeypatch.setattr("shutil.which", lambda _n: "/usr/bin/grim")
    cmds = []

    def fake_run(cmd, **kwargs):
        cmds.append((cmd, kwargs))
        return NS(returncode=0, stdout=b"PNG_BYTES")

    monkeypatch.setattr(fb.subprocess, "run", fake_run)
    monkeypatch.setattr("crescent.pipeline.subprocess.run", fake_run)

    out_region = fb.grab_region_grim(10, 20, 300, 100)
    out_full = CaptureService._grab_grim_full()

    assert out_region == b"PNG_BYTES"
    assert out_full == b"PNG_BYTES"
    assert cmds[0][0] == ["grim", "-l", "0", "-g", "10,20 300x100", "-"]
    assert cmds[1][0] == ["grim", "-l", "0", "-"]
    assert cmds[0][1].get("capture_output") is True

    monkeypatch.setattr(fb.subprocess, "run", lambda *a, **k: NS(returncode=1, stdout=b""))
    assert fb.grab_region_grim(0, 0, 10, 10) is None


def test_pipeline_reconfigure_reuses_warm_ocr_and_chain_when_unchanged(qapp, monkeypatch):
    from dataclasses import asdict

    from crescent.config import AppConfig, Profile, Region
    from crescent.pipeline import TranslationPipeline
    from crescent.ui.worker import PipelineWorker

    built = {"ocr": 0, "chain": 0, "warmup": 0}

    def fake_build_ocr(self):
        built["ocr"] += 1
        return NS(warmup=lambda: built.__setitem__("warmup", built["warmup"] + 1) or True)

    def fake_build_chain(self):
        built["chain"] += 1
        return NS(translators=[])

    monkeypatch.setattr(TranslationPipeline, "_build_ocr", fake_build_ocr)
    monkeypatch.setattr(TranslationPipeline, "_build_chain", fake_build_chain)

    w = PipelineWorker(wayland=True)
    cfg = AppConfig()
    prof = Profile(name="p", region=Region(10, 20, 300, 100))

    w.configure(asdict(cfg), asdict(prof))
    ocr0, chain0 = w.pipeline.ocr, w.pipeline.chain
    assert built == {"ocr": 1, "chain": 1, "warmup": 1}

    # Changing region or overlay settings must NOT rebuild OCR/chain or re-warmup.
    prof.region = Region(50, 60, 500, 200)
    cfg.overlay_anchor = "manual"
    cfg.overlay_offset_x = 123
    w.configure(asdict(cfg), asdict(prof))
    assert w.pipeline.ocr is ocr0
    assert w.pipeline.chain is chain0
    assert built == {"ocr": 1, "chain": 1, "warmup": 1}

    # Changing translator config rebuilds chain ONLY (OCR stays warm).
    cfg.ollama_model = "translategemma:4b"
    w.configure(asdict(cfg), asdict(prof))
    assert w.pipeline.ocr is ocr0
    assert w.pipeline.chain is not chain0
    assert built == {"ocr": 1, "chain": 2, "warmup": 1}

    # Changing OCR settings rebuilds OCR and runs warmup once more.
    cfg.ocr_color_mode = "bright"
    w.configure(asdict(cfg), asdict(prof))
    assert w.pipeline.ocr is not ocr0
    assert built == {"ocr": 2, "chain": 2, "warmup": 2}


def _solid_bgrx(w: int, h: int, val: int) -> bytes:
    return bytes([val, val, val, 0]) * (w * h)


def _checker_bgrx(w: int, h: int, val: int) -> bytes:
    out = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            v = min(255, val + 90) if ((x // 4 + y // 4) % 2) else val
            idx = (y * w + x) * 4
            out[idx] = out[idx + 1] = out[idx + 2] = v
    return bytes(out)


def test_pipeline_worker_portal_fast_gate_uses_raw_frames_without_png(qapp, monkeypatch):
    from crescent.capture.region import RawFrame
    from crescent.config import Profile, Region
    from crescent.frame_gate import FrameGate
    from crescent.pipeline import CaptureService, PipelineResult
    from crescent.ui.worker import PipelineWorker

    crop_calls = []
    orig_crop = CaptureService._crop_bgrx

    def spy_crop(*args):
        crop_calls.append(True)
        return orig_crop(*args)

    monkeypatch.setattr(CaptureService, "_crop_bgrx", staticmethod(spy_crop))

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 48, 48))
    w._auto_mode = "analysis"
    w.gate = FrameGate(stable_ticks=1, stability_threshold=0.5, consistency_threshold=0.95)
    runs = []
    w.pipeline = NS(run=lambda image, ctx, **kw: runs.append(image) or PipelineResult(
        src="hi", dst="merhaba", provider="google"))
    results, skipped = [], []
    w.resultReady.connect(lambda rid, res: results.append(res))
    w.skipped.connect(skipped.append)

    env1 = {"frame": (_solid_bgrx(48, 48, 120), 48, 48), "source_type": "window",
            "position": None, "required": True}
    # Tick 1 (first sighting): skipped without any PNG encode!
    w.process(1, env1, [], False)
    assert skipped == [1] and crop_calls == []
    # Tick 2 (settled): OCRs the raw frame directly, still no PNG encode.
    w.process(2, env1, [], False)
    assert len(results) == 1 and crop_calls == []
    assert isinstance(runs[-1], RawFrame)
    # Tick 3 (same frame): skipped without any PNG encode!
    w.process(3, env1, [], False)
    assert skipped == [1, 3] and crop_calls == []


def _solid_png(w: int, h: int, val: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (val, val, val)).save(buf, format="PNG")
    return buf.getvalue()


def _checker_png(w: int, h: int, val: int) -> bytes:
    img = Image.new("RGB", (w, h), (val, val, val))
    px = img.load()
    for y in range(h):
        for x in range(w):
            if (x // 4 + y // 4) % 2:
                px[x, y] = (min(255, val + 90), min(255, val + 90), min(255, val + 90))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_frame_similarity_tuple_uses_min_not_mean():
    from crescent.frame_gate import frame_gray, frame_similarity

    s0 = frame_gray(_solid_png(48, 48, 120))
    s1 = frame_gray(_checker_png(48, 48, 120))
    assert s0 is not None and s1 is not None
    assert frame_similarity((), ()) == 0.0
    assert frame_similarity((s0,), (s0, s1)) == 0.0
    assert frame_similarity((s0, s0), (s0, s0)) == 1.0
    single_diff = frame_similarity(s0, s1)
    assert single_diff < 0.95
    assert frame_similarity((s0, s0), (s0, s1)) == single_diff


def test_pipeline_worker_multiregion_detects_change_in_extra_region(qapp):
    from crescent.config import Profile, Region
    from crescent.frame_gate import FrameGate
    from crescent.pipeline import CaptureResult, PipelineResult
    from crescent.ui.worker import PipelineWorker

    class MultiCapture:
        def __init__(self):
            self.p0 = _solid_png(48, 48, 120)
            self.p1 = _solid_png(48, 48, 120)

        def grab_all(self, profile, frame=None):
            return [
                CaptureResult(self.p0, "stub", 48, 48, 0),
                CaptureResult(self.p1, "stub", 48, 48, 0),
            ]

    w = PipelineWorker(wayland=True)
    w.profile = Profile(name="t", region=Region(0, 0, 48, 48),
                        extra_regions=[{"x": 50, "y": 0, "w": 48, "h": 48}])
    w.capture = MultiCapture()
    w._auto_mode = "analysis"
    w.gate = FrameGate(stable_ticks=1, stability_threshold=0.5, consistency_threshold=0.95)
    runs = []
    w.pipeline = NS(run_all=lambda pngs, ctx, **kw: runs.append(len(pngs)) or PipelineResult(
        src="a\nb", dst="x\ny", provider="google"))
    results = []
    w.resultReady.connect(lambda rid, res: results.append(rid))

    w.process(1, None, [], False)
    w.process(2, None, [], False)
    assert len(results) == 1 and runs == [2]

    # Only region 1 changes (checkerboard); region 0 is still solid 120.
    w.capture.p1 = _checker_png(48, 48, 120)
    w.process(3, None, [], False)  # new extra region seen
    w.process(4, None, [], False)  # settled -> must re-OCR!
    assert len(results) == 2 and runs == [2, 2]


def test_history_filter_matches_provider_variants_and_avoids_deprecation_warning(qapp):
    import warnings

    from crescent.history import History
    from crescent.ui.models import HistoryFilterModel, HistoryModel

    h = History(limit=20)
    m = HistoryModel(h)
    m.add("s1", "d1", "ollama-translategemma:translategemma:4b", "rapid")
    m.add("s2", "d2", "ollama-generic:qwen2.5:7b", "rapid")
    m.add("s3", "d3", "google", "rapid")

    f = HistoryFilterModel()
    f.setSourceModel(m)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", DeprecationWarning)
        f.setProviderFilter("ollama")
        assert f.count == 2
        assert {f.entryAt(0)["provider"], f.entryAt(1)["provider"]} == {
            "ollama-translategemma:translategemma:4b",
            "ollama-generic:qwen2.5:7b",
        }
        f.setProviderFilter("google")
        assert f.count == 1
        assert f.entryAt(0)["provider"] == "google"
        f.setProviderFilter("all")
        assert f.count == 3

    deprecations = [w for w in caught if issubclass(w.category, DeprecationWarning)]
    assert deprecations == []
