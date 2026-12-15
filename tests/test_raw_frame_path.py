"""Raw-frame portal path: no PNG encode/decode on live ticks."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from crescent.capture.region import (
    RawFrame,
    crop_raw_frame,
    image_size,
    raw_frame_gray,
)
from crescent.config import AppConfig, Profile, Region
from crescent.frame_gate import FrameGate, frame_gray
from crescent.ocr.manga import MangaOcrEngine
from crescent.ocr.pipeline import OcrPipeline, OcrResult
from crescent.ocr.preprocess import preprocess_array
from crescent.ocr.rapid import RapidOcrEngine
from crescent.pipeline import (
    CaptureService,
    PipelineResult,
    TranslationPipeline,
    _png_from_bgrx,
)
from crescent.translate.base import TranslateResult
from crescent.translate.chain import ChainResult


def _bgrx(width: int = 80, height: int = 40, seed: int = 0) -> bytes:
    xs = np.arange(width, dtype=np.int32)[None, :]
    ys = np.arange(height, dtype=np.int32)[:, None]
    arr = np.empty((height, width, 4), dtype=np.uint8)
    arr[:, :, 0] = ((xs * 3 + ys * 5 + seed) % 256).astype(np.uint8)       # B
    arr[:, :, 1] = ((xs * 7 + ys * 2 + seed * 3) % 256).astype(np.uint8)   # G
    arr[:, :, 2] = ((xs + ys * 11 + seed * 5) % 256).astype(np.uint8)      # R
    arr[:, :, 3] = 255
    return arr.tobytes()


def _profile(region: Region | None = None, **kwargs) -> Profile:
    return Profile(name="raw-test", region=region or Region(8, 5, 40, 20), **kwargs)


def _envelope(raw: bytes, w: int, h: int, source: str = "window",
              position=None, required: bool = True) -> dict:
    return {
        "frame": (raw, w, h),
        "source_type": source,
        "position": position,
        "required": required,
    }


class _FakeRapid:
    def __init__(self):
        self.arrays: list = []

    def recognize_array(self, arr):
        self.arrays.append(np.array(arr, copy=True))
        h, w = arr.shape[0], arr.shape[1]
        return ["テスト"], [(10.0, 10.0, w / 2, h / 2)], 0.9, {"det": 1.0, "rec": 2.0}

    def warmup(self):
        return True


class _FakeChain:
    def __init__(self):
        self.calls = []

    def translate(self, text, src="Japanese", dst="English", context=None):
        self.calls.append((text, src, dst, list(context or [])))
        return ChainResult(TranslateResult("test translation", "stub"), [],
                           [], total_ms=1)


# -- equivalence --------------------------------------------------------------

def test_raw_preprocess_and_signature_match_legacy_png():
    w, h = 80, 40
    raw = _bgrx(w, h)
    env = _envelope(raw, w, h)
    profile = _profile()
    svc = CaptureService(wayland=True)

    cap = svc.grab(profile, env)
    assert cap is not None and cap.raw_frame is not None
    assert (cap.width, cap.height) == (40, 20)
    png = svc._portal_png(env, profile)
    assert png is not None
    # Lazy PNG encoding is byte-identical to the legacy crop+encode path.
    assert cap.png == png

    for mode in ("gray", "color", "bright"):
        arr_raw, orig_raw = preprocess_array(cap.raw_frame, color_mode=mode)
        arr_png, orig_png = preprocess_array(png, color_mode=mode)
        assert orig_raw == orig_png == (40, 20)
        assert arr_raw is not None
        assert np.array_equal(arr_raw, arr_png), mode

    sig_raw = raw_frame_gray(cap.raw_frame, 48)
    sig_png = frame_gray(png, 48)
    assert sig_raw is not None and sig_png is not None
    assert np.array_equal(sig_raw, sig_png)

    residual = _FakeRapid()
    pipe_raw = TranslationPipeline(
        AppConfig(src_lang="Japanese", dst_lang="English", auto_detect_lang=False),
        profile, ocr=OcrPipeline(mode="rapid", rapid=residual, engine_name="rapid"),
        chain=_FakeChain())
    pipe_png = TranslationPipeline(
        AppConfig(src_lang="Japanese", dst_lang="English", auto_detect_lang=False),
        profile, ocr=OcrPipeline(mode="rapid", rapid=_FakeRapid(), engine_name="rapid"),
        chain=_FakeChain())
    out_raw = pipe_raw.run(cap.raw_frame)
    out_png = pipe_png.run(png)
    assert out_raw.src == out_png.src
    assert out_raw.boxes == out_png.boxes
    assert out_raw.confidence == out_png.confidence
    assert np.array_equal(residual.arrays[0], pipe_png.ocr.rapid.arrays[0])


def test_preprocess_accepts_rawframe_tuple_and_ndarray_equivalently():
    w, h = 64, 24
    raw = _bgrx(w, h, seed=7)
    arr = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4).copy()
    rgb = np.ascontiguousarray(arr[:, :, 2::-1])

    frame = RawFrame(raw, w, h, "BGRx")
    tuple_frame = (raw, w, h)
    ndarray_frame = RawFrame(arr, w, h, "BGRx")
    a_frame, o1 = preprocess_array(frame)
    a_tuple, o2 = preprocess_array(tuple_frame)
    a_nd, o3 = preprocess_array(ndarray_frame)
    a_rgb, o4 = preprocess_array(rgb)
    assert (o1, o2, o3, o4) == ((w, h),) * 4
    assert np.array_equal(a_frame, a_tuple)
    assert np.array_equal(a_frame, a_nd)
    assert np.array_equal(a_frame, a_rgb)
    assert image_size(frame) == image_size(arr) == (w, h)


# -- reuse --------------------------------------------------------------------

def test_portal_tick_reuses_region_crop_and_grayscale_signature(monkeypatch):
    w, h = 80, 40
    env = _envelope(_bgrx(w, h), w, h)
    profile = _profile()
    profile.extra_regions = [{"x": 50, "y": 10, "w": 20, "h": 12}]
    svc = CaptureService(wayland=True)

    import crescent.pipeline as pipeline_mod
    orig_crop = pipeline_mod.crop_raw_frame
    crop_calls = []

    def spy_crop(frame, *args, **kwargs):
        crop_calls.append(args)
        return orig_crop(frame, *args, **kwargs)

    monkeypatch.setattr(pipeline_mod, "crop_raw_frame", spy_crop)

    from PIL import Image as _Image
    orig_frombytes = _Image.frombytes
    frombytes_calls = []

    def spy_frombytes(*args, **kwargs):
        frombytes_calls.append(args[0] if args else kwargs.get("mode"))
        return orig_frombytes(*args, **kwargs)

    monkeypatch.setattr(_Image, "frombytes", spy_frombytes)

    main_raw = svc._portal_raw(env, profile)
    assert main_raw is not None and len(crop_calls) == 1
    sig1 = svc.portal_gray_signatures(profile, env)
    caps = svc.grab_all(profile, env)
    sig2 = svc.portal_gray_signatures(profile, env)

    assert len(caps) == 2
    assert caps[0].raw_frame is main_raw
    assert svc._portal_raw(env, profile) is main_raw
    assert isinstance(sig1, tuple) and isinstance(sig2, tuple)
    assert all(a is b for a, b in zip(sig1, sig2))
    # Main + extra regions: one crop each, one PIL decode each (shared by the
    # grayscale signature and the later preprocessing pass).
    assert len(crop_calls) == 2  # main crop + extra crop
    assert frombytes_calls.count("RGB") == 2
    pil = main_raw.to_pil()
    assert main_raw.to_pil() is pil
    arr, _ = preprocess_array(main_raw)
    assert arr is not None
    assert frombytes_calls.count("RGB") == 2  # preprocessing reused the PIL cache


# -- fallbacks ----------------------------------------------------------------

def test_capture_falls_back_to_legacy_png_when_raw_conversion_fails(monkeypatch):
    w, h = 80, 40
    env = _envelope(_bgrx(w, h), w, h)
    profile = _profile()
    svc = CaptureService(wayland=True)
    legacy = svc._portal_png(env, profile)
    assert legacy

    calls = []

    def boom(*args, **kwargs):
        calls.append(True)
        raise ValueError("raw conversion failed")

    png_calls = []
    orig_png = svc._portal_png

    def spy_png(*args, **kwargs):
        png_calls.append(True)
        return orig_png(*args, **kwargs)

    monkeypatch.setattr(svc, "_portal_raw", boom)
    monkeypatch.setattr(svc, "_portal_png", spy_png)
    cap = svc.grab(profile, env)
    assert calls and png_calls
    assert cap is not None and cap.raw_frame is None
    assert cap.png == legacy


def test_ocr_falls_back_to_legacy_png_when_raw_conversion_fails(monkeypatch):
    w, h = 60, 20
    frame = RawFrame(_bgrx(w, h), w, h, "BGRx")

    def boom(self):
        raise RuntimeError("raw pil conversion failed")

    monkeypatch.setattr(RawFrame, "to_pil", boom)

    class LegacyRapid:
        def __init__(self):
            self.calls = []

        def recognize_array(self, arr):
            self.calls.append(("array", arr.shape))
            return [], [], 0.0, {}

        def recognize_with_boxes(self, image):
            assert isinstance(image, (bytes, bytearray))
            assert bytes(image).startswith(b"\x89PNG\r\n\x1a\n")
            self.calls.append(("png",))
            return ["fallback"], [(1.0, 2.0, 10.0, 5.0)], 0.5, {"det": 1.0}

    rapid = LegacyRapid()
    res = OcrPipeline(mode="rapid", rapid=rapid, engine_name="rapid").run(frame)
    assert res.text == "fallback"
    assert rapid.calls and rapid.calls[-1] == ("png",)


# -- lazy PNG / online / adapters ---------------------------------------------

def test_raw_tick_avoids_png_encode_and_decode_and_keeps_lazy_preview(
        qapp, monkeypatch):
    import PIL.Image as pil_image

    saves = []
    opens = []
    orig_save = pil_image.Image.save
    orig_open = pil_image.open

    def spy_save(self, *args, **kwargs):
        saves.append(True)
        return orig_save(self, *args, **kwargs)

    def spy_open(*args, **kwargs):
        opens.append(True)
        return orig_open(*args, **kwargs)

    monkeypatch.setattr(pil_image.Image, "save", spy_save)
    monkeypatch.setattr(pil_image, "open", spy_open)

    w, h = 96, 48
    raw = _bgrx(w, h)
    profile = _profile(Region(0, 0, w, h))
    rapid = _FakeRapid()
    pipe = TranslationPipeline(
        AppConfig(src_lang="Japanese", dst_lang="English", auto_detect_lang=False),
        profile,
        ocr=OcrPipeline(mode="rapid", rapid=rapid, engine_name="rapid"),
        chain=_FakeChain())

    from crescent.ui.worker import PipelineWorker
    worker = PipelineWorker(wayland=True)
    worker.profile = profile
    worker.capture = CaptureService(wayland=True)
    worker.pipeline = pipe
    worker._auto_mode = "analysis"
    worker.gate = FrameGate(stable_ticks=1, stability_threshold=0.5,
                            consistency_threshold=0.95)
    results, skipped = [], []
    worker.resultReady.connect(lambda rid, res: results.append(res))
    worker.skipped.connect(skipped.append)

    env = _envelope(raw, w, h)
    worker.process(1, env, [], False)
    assert skipped == [1]
    worker.process(2, env, [], False)
    assert len(results) == 1
    assert rapid.arrays, "OCR should receive the raw/signature-backed array"
    assert saves == [] and opens == [], "raw tick must not encode or decode PNG"
    res = results[0]
    assert res.raw_frame is not None
    assert res.capture_width == w and res.capture_height == h

    # Preview/history PNG remains available lazily, encoded at most once.
    png = res.png
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert saves == [True] and opens == []
    assert res.png == png and saves == [True]


def test_online_ocr_encodes_raw_lazily_only_when_an_engine_runs(monkeypatch):
    frame = RawFrame(_bgrx(40, 16), 40, 16, "BGRx")
    encode_calls = []
    orig_to_png = RawFrame.to_png

    def spy_to_png(self, *args, **kwargs):
        encode_calls.append(True)
        return orig_to_png(self, *args, **kwargs)

    monkeypatch.setattr(RawFrame, "to_png", spy_to_png)

    class Unavailable:
        def available(self):
            return False

        def recognize(self, image):  # pragma: no cover - must not run
            raise AssertionError("unavailable engine called")

    res = OcrPipeline(mode="ocrspace", ocrspace=Unavailable()).run(frame)
    assert res.text == "" and encode_calls == []

    res = OcrPipeline(mode="ocrspace").run(frame)
    assert res.text == "" and encode_calls == []

    class Online:
        def __init__(self):
            self.payloads = []

        def available(self):
            return True

        def recognize(self, image):
            self.payloads.append(bytes(image))
            return ["online"], [], 0.0

    online = Online()
    res = OcrPipeline(mode="gvision", gvision=online).run(frame)
    assert res.text == "online"
    assert encode_calls == [True]
    assert online.payloads and online.payloads[0].startswith(b"\x89PNG\r\n\x1a\n")


def test_adapters_accept_raw_frames_without_png_roundtrip(monkeypatch):
    w, h = 48, 20
    frame = RawFrame(_bgrx(w, h), w, h, "BGRx")

    # Rapid adapter preprocesses raw directly and hands the ndarray onward.
    rapid = RapidOcrEngine()
    seen = []
    monkeypatch.setattr(
        rapid, "recognize_array",
        lambda arr: seen.append(tuple(arr.shape)) or (
            ["rapid"], [(1.0, 2.0, 3.0, 4.0)], 0.8, {"det": 1.0}))
    lines, _boxes, _conf, _stages = rapid.recognize_with_boxes(frame)
    assert lines == ["rapid"]
    assert seen == [(h, w, 3)]

    # Manga adapter receives a PIL image (no PNG bytes encoded/decoded).
    saves = []
    orig_save = Image.Image.save

    def spy_save(self, *args, **kwargs):
        saves.append(True)
        return orig_save(self, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", spy_save)

    class FakeManga:
        def __init__(self):
            self.images = []

        def __call__(self, img):
            self.images.append(img)
            return "マンガ"

    fake_manga = FakeManga()
    manga = MangaOcrEngine()
    monkeypatch.setattr(manga, "available", lambda: True)
    monkeypatch.setattr(manga, "_ensure", lambda: fake_manga)
    lines, _boxes, _conf = manga.recognize_with_boxes(frame)
    assert lines == ["マンガ"]
    assert fake_manga.images and fake_manga.images[0].mode == "RGB"
    assert saves == []


def test_tesseract_raw_encodes_png_lazily_only_for_subprocess(monkeypatch):
    import crescent.ocr.tesseract as tess_mod

    frame = RawFrame(_bgrx(48, 20), 48, 20, "BGRx")
    encode_calls = []
    orig_to_png = RawFrame.to_png

    def spy_to_png(self, *args, **kwargs):
        encode_calls.append(True)
        return orig_to_png(self, *args, **kwargs)

    monkeypatch.setattr(RawFrame, "to_png", spy_to_png)
    eng = tess_mod.TesseractEngine()

    monkeypatch.setattr(tess_mod, "available", lambda: False)
    assert eng.recognize(frame) == ([], [], 0.0)
    assert encode_calls == []

    monkeypatch.setattr(tess_mod, "available", lambda: True)
    payloads = []

    def fake_run(cmd, **kwargs):
        payloads.append(Path(cmd[1]).read_bytes())
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(tess_mod.subprocess, "run", fake_run)
    eng.recognize(frame)
    assert encode_calls == [True]
    assert payloads and payloads[0].startswith(b"\x89PNG\r\n\x1a\n")


# -- PNG image / one-shot compatibility ---------------------------------------

def test_png_bytes_image_one_shot_and_png_capture_paths_stay_supported(monkeypatch):
    w, h = 64, 24
    png = _png_from_bgrx(_bgrx(w, h), w, h)

    class RecordingOcr:
        def __init__(self):
            self.images = []

        def run(self, image):
            self.images.append(image)
            return OcrResult(["hello"], "hello", "stub",
                             [(1.0, 2.0, 3.0, 4.0)], 0.9, {})

    ocr = RecordingOcr()
    pipe = TranslationPipeline(
        AppConfig(src_lang="English", dst_lang="Turkish", auto_detect_lang=False),
        _profile(Region(0, 0, w, h)), ocr=ocr, chain=_FakeChain())
    res = pipe.run_oneshot(png, capture_backend="image")
    assert ocr.images == [png]
    assert res.png == png
    assert (res.capture_width, res.capture_height) == (w, h)

    monkeypatch.setattr("crescent.pipeline.grab_region_mss", lambda *a: png)
    cap = CaptureService(wayland=False, backend="mss").grab(_profile())
    assert cap is not None and cap.raw_frame is None
    assert cap.png == png


# -- gate modes ---------------------------------------------------------------

def test_raw_portal_gate_modes_pass_raw_frames_without_png(qapp, monkeypatch):
    import PIL.Image as pil_image

    saves = []
    orig_save = pil_image.Image.save

    def spy_save(self, *args, **kwargs):
        saves.append(True)
        return orig_save(self, *args, **kwargs)

    monkeypatch.setattr(pil_image.Image, "save", spy_save)

    from crescent.ui.worker import PipelineWorker

    class StubPipeline:
        def __init__(self):
            self.images = []

        def run(self, image, context=None, **kwargs):
            self.images.append(image)
            return PipelineResult(src="hi", dst="selam", provider="stub")

    w, h = 48, 48
    raw_hi = _bgrx(w, h, seed=1)
    raw_lo = _bgrx(w, h, seed=200)
    profile = _profile(Region(0, 0, w, h))

    # analysis: first sighting skip, settled OCR raw, same frame skip.
    worker = PipelineWorker(wayland=True)
    worker.profile = profile
    worker.capture = CaptureService(wayland=True)
    worker.pipeline = StubPipeline()
    worker._auto_mode = "analysis"
    worker.gate = FrameGate(stable_ticks=1, stability_threshold=0.5,
                            consistency_threshold=0.95)
    results, skipped = [], []
    worker.resultReady.connect(lambda rid, res: results.append(rid))
    worker.skipped.connect(skipped.append)
    env_hi = _envelope(raw_hi, w, h)
    worker.process(1, env_hi, [], False)
    worker.process(2, env_hi, [], False)
    worker.process(3, env_hi, [], False)
    assert skipped == [1, 3] and results == [2]
    assert isinstance(worker.pipeline.images[-1], RawFrame)

    # trigger: poll until two similar frames settle, then OCR once.
    worker2 = PipelineWorker(wayland=True)
    worker2.profile = profile
    worker2.capture = CaptureService(wayland=True)
    worker2.pipeline = StubPipeline()
    worker2._auto_mode = "trigger"
    worker2._trigger_threshold = 0.95
    trigger_results, trigger_skipped = [], []
    worker2.resultReady.connect(lambda rid, res: trigger_results.append(rid))
    worker2.skipped.connect(trigger_skipped.append)
    worker2.process(1, env_hi, [], False)
    worker2.process(2, env_hi, [], False)
    assert trigger_results == [2] and trigger_skipped == [1]
    assert isinstance(worker2.pipeline.images[-1], RawFrame)

    # period: identical raw frame skips by digest; changed raw frame OCRs.
    worker3 = PipelineWorker(wayland=True)
    worker3.profile = profile
    worker3.capture = CaptureService(wayland=True)
    worker3.pipeline = StubPipeline()
    worker3._auto_mode = "period"
    worker3.gate = None
    period_results, period_skipped = [], []
    worker3.resultReady.connect(lambda rid, res: period_results.append(rid))
    worker3.skipped.connect(period_skipped.append)
    worker3.process(1, env_hi, [], False)
    worker3.process(2, env_hi, [], False)
    worker3.process(3, _envelope(raw_lo, w, h), [], False)
    assert period_results == [1, 3] and period_skipped == [2]
    assert all(isinstance(img, RawFrame) for img in worker3.pipeline.images)
    assert saves == []


# -- buffer safety ------------------------------------------------------------

def test_raw_frames_copy_mutable_backing_buffers_and_crops():
    w, h = 8, 4
    raw = _bgrx(w, h)
    mutable = bytearray(raw)
    frame = RawFrame(memoryview(mutable), w, h, "BGRx")
    assert isinstance(frame.data, bytes) and frame.data == raw
    mutable[:] = b"\x00" * len(mutable)
    assert frame.data == raw

    arr = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4).copy()
    arr_frame = RawFrame(arr, w, h, "BGRx")
    crop = crop_raw_frame(arr_frame, 2, 1, 3, 2)
    assert crop is not None
    expected = np.array(crop.data, copy=True)
    arr[:] = 0
    assert np.array_equal(crop.data, expected)


def test_portal_capture_frame_copies_reused_gst_buffer(monkeypatch):
    import sys
    from types import ModuleType
    from types import SimpleNamespace as NS

    from crescent.capture.portal import PortalCapture, PortalStream

    class Variant:
        pass

    gst = NS(init=lambda _: None, State=NS(NULL=0, PLAYING=1, PAUSED=2),
             StateChangeReturn=NS(FAILURE=-1), MessageType=NS(ERROR=1, EOS=2),
             MapFlags=NS(READ=1))
    video = NS(VideoInfo=NS(new_from_caps=lambda caps: caps),
               buffer_get_video_meta=lambda buf: buf.meta)
    gio = NS(DBusSignalFlags=NS(NONE=0), DBusCallFlags=NS(NONE=0),
             BusType=NS(SESSION=0))
    glib = NS(Variant=Variant, MainLoop=object, timeout_add=lambda *a: 1,
              source_remove=lambda ident: None, VariantType=NS(new=lambda s: s))
    module = ModuleType("gi")
    module.require_version = lambda *args: None
    repository = ModuleType("gi.repository")
    repository.Gst, repository.GstVideo = gst, video
    repository.Gio, repository.GLib = gio, glib
    monkeypatch.setitem(sys.modules, "gi", module)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)

    backing = bytearray(b"ABCDEFGHIJKLMNOP")
    buf = NS(meta=None, map=lambda flags: (True, NS(data=memoryview(backing))),
             unmap=lambda mi: None)
    caps = NS(width=4, height=1, stride=[16], offset=[0])
    sample = NS(get_buffer=lambda: buf, get_caps=lambda: caps)
    cap = PortalCapture()
    cap._sink = NS(emit=lambda *a: sample, get_property=lambda name: False)
    cap._pipe = NS(get_bus=lambda: NS(pop_filtered=lambda mask: None))
    cap.stream = PortalStream(-1, 4, 1, 0)

    frame = cap.frame()
    assert frame == (b"ABCDEFGHIJKLMNOP", 4, 1)
    backing[:] = b"aaaaaaaaaaaaaaaa"
    # The returned frame is an immutable copy, not a view into the buffer.
    assert frame == (b"ABCDEFGHIJKLMNOP", 4, 1)
    # While idle the cached copy is reused rather than re-reading the buffer.
    cap._sink.emit = lambda *a: None
    assert cap.frame() == (b"ABCDEFGHIJKLMNOP", 4, 1)
    raw_frame = cap.frame_raw()
    assert isinstance(raw_frame, RawFrame)
    assert raw_frame.data == b"ABCDEFGHIJKLMNOP"
