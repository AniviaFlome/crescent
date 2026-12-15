"""One-shot OCR for temporary screen rectangles and dropped/opened images."""
from __future__ import annotations

import io
import time
from dataclasses import asdict
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
from typing import ClassVar

import pytest
from PIL import Image, ImageDraw

from crescent.capture.imagefile import (
    image_bytes_to_png,
    is_image_path,
    load_image_file,
)
from crescent.config import AppConfig, Profile, Region
from crescent.ocr.pipeline import OcrResult
from crescent.pipeline import CaptureResult, PipelineResult, TranslationPipeline
from crescent.translate.base import TranslateResult
from crescent.translate.chain import ChainResult, TranslationAttempt
from crescent.ui.worker import InputCancellation, PipelineWorker


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class FixedOcr:
    def __init__(self, text: str = "Image line", boxes=None,
                 release: Event | None = None):
        self.text = text
        self.boxes = list(boxes or [(1.0, 2.0, 30.0, 12.0)])
        self.pngs: list[bytes] = []
        self.started = Event()
        self.release = release

    def run(self, png: bytes) -> OcrResult:
        self.pngs.append(png)
        self.started.set()
        if self.release is not None:
            self.release.wait(3.0)
        text = self.text
        lines = [text] if text else []
        boxes = self.boxes if text else []
        return OcrResult(lines, text, "stubocr", boxes, 0.82,
                         {"det": 1.0} if text else {})


class FakeChain:
    def __init__(self, dst: str = "çeviri", mapping=None,
                 release: Event | None = None):
        self.dst = dst
        self.mapping = mapping or {}
        self.release = release
        self.calls: list[tuple] = []
        self.started = Event()

    def translate(self, text, src="English", dst="Turkish", context=None):
        self.calls.append((text, src, dst, list(context or [])))
        self.started.set()
        if self.release is not None:
            self.release.wait(3.0)
        out = self.mapping.get(text, self.dst)
        return ChainResult(
            TranslateResult(out, "stub"), [],
            [TranslationAttempt("stub", True, 1)], total_ms=1)


def _make_pipeline(*, ocr=None, chain=None, profile=None):
    cfg = AppConfig(src_lang="English", dst_lang="Turkish",
                    auto_detect_lang=False)
    prof = profile or Profile(name="p", region=Region(100, 120, 300, 90))
    pipe = TranslationPipeline(cfg, prof, ocr=ocr or FixedOcr(),
                               chain=chain or FakeChain())
    return pipe, cfg, prof


def _job(cfg, profile, **extra):
    job = {
        "cfg": asdict(cfg),
        "profile": asdict(profile),
        "context": ["ctx"],
        "cancel": InputCancellation(),
        "translation_memory_path": "",
    }
    job.update(extra)
    return job


def _worker(pipe):
    worker = PipelineWorker(wayland=False)
    worker.cfg = pipe.cfg
    worker.profile = pipe.profile
    worker.pipeline = pipe
    results: list[tuple[int, dict]] = []
    worker.inputReady.connect(lambda rid, res: results.append((rid, res)))
    return worker, results


def wait_until(predicate, timeout=4.0):
    from PySide6.QtTest import QTest

    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(5)
    assert predicate(), "Timed out waiting for one-shot worker result"


# -- shared pipeline isolation ------------------------------------------------

def test_pipeline_run_oneshot_isolates_live_dedup_state():
    ocr = FixedOcr("Same line")
    chain = FakeChain(dst="Aynı satır")
    pipe, _cfg, _profile = _make_pipeline(ocr=ocr, chain=chain)
    png = _png_bytes(Image.new("L", (120, 60), 240))
    assert pipe._last is None

    r1 = pipe.run_oneshot(png, capture_backend="image")
    assert r1.src == "Same line" and r1.dst == "Aynı satır"
    assert not r1.skipped and r1.capture_backend == "image"
    assert len(chain.calls) == 1
    assert pipe._last is None, "one-shot must not seed the live dedup memory"

    # A normal capture of the same text still translates (not skipped).
    r2 = pipe.run(png)
    assert r2.dst == "Aynı satır" and not r2.skipped
    assert len(chain.calls) == 2
    saved = pipe._last
    assert saved == ("Same line", "Aynı satır", "stub")

    # One-shot translates even when the text matches the live _last, and
    # restores the live dedup tuple afterwards.
    r3 = pipe.run_oneshot(png, capture_backend="region")
    assert r3.dst == "Aynı satır" and not r3.skipped
    assert r3.capture_backend == "region"
    assert len(chain.calls) == 3
    assert pipe._last == saved

    r4 = pipe.run(png)
    assert r4.skipped is True
    assert len(chain.calls) == 3


# -- worker one-shot jobs -----------------------------------------------------

def test_worker_temp_region_crops_without_mutating_profile_or_gate():
    pipe, cfg, profile = _make_pipeline(
        ocr=FixedOcr("Area line"), chain=FakeChain(dst="Alan"))
    worker, results = _worker(pipe)
    cropped = _png_bytes(Image.new("RGB", (60, 40), (10, 20, 30)))
    seen: list[tuple] = []

    class FakeCapture:
        def grab(self, prof, portal_frame=None):
            seen.append((prof.region.as_tuple(), prof.region_window_local,
                         portal_frame))
            return CaptureResult(cropped, "fakecap", 60, 40, 7)

    worker.capture = FakeCapture()
    worker._last_periodic_hash = "keep"
    trigger_last = object()
    worker._trigger_last = trigger_last
    gate_before = worker.gate
    portal_frame = {"source_type": "window", "frame": None, "required": False}

    worker.translateInput(21, _job(
        cfg, profile, kind="region", rect=[12, 34, 56, 44],
        window_local=True, portal_frame=portal_frame))

    assert len(results) == 1
    rid, res = results[0]
    assert rid == 21
    assert res["src"] == "Area line" and res["dst"] == "Alan"
    assert res["provider"] == "stub" and res["engine"] == "stubocr"
    assert res["confidence"] == pytest.approx(0.82)
    assert res["capture_png"] == cropped
    assert res["capture_width"] == 60 and res["capture_height"] == 40
    assert res["boxes"] == [(1.0, 2.0, 30.0, 12.0)]
    assert res["kind"] == "region" and res["ocr"] is True
    assert seen == [((12, 34, 56, 44), True, portal_frame)]
    # Active profile region is untouched in both the job snapshot and worker.
    assert profile.region.as_tuple() == (100, 120, 300, 90)
    assert worker.profile.region.as_tuple() == (100, 120, 300, 90)
    assert pipe._last is None
    assert worker._last_periodic_hash == "keep"
    assert worker._trigger_last is trigger_last
    assert worker.gate is gate_before
    assert pipe.ocr.pngs[-1] == cropped

    # Pre-cancelled job does nothing at all.
    canceled = InputCancellation()
    canceled.set()
    worker.translateInput(22, _job(
        cfg, profile, kind="region", rect=[1, 2, 30, 30],
        cancel=canceled))
    assert len(results) == 1 and len(seen) == 1


def test_worker_image_job_routes_through_shared_ocr_and_translation(tmp_path):
    img = Image.new("RGB", (180, 90), (240, 240, 240))
    ImageDraw.Draw(img).rectangle((20, 30, 160, 60), fill=(20, 20, 20))
    path = tmp_path / "shot.png"
    img.save(path)
    ocr = FixedOcr("Image line")
    chain = FakeChain(dst="Görsel")
    pipe, cfg, profile = _make_pipeline(ocr=ocr, chain=chain)
    worker, results = _worker(pipe)

    worker.translateInput(31, _job(
        cfg, profile, kind="image", image_path=str(path)))

    assert len(results) == 1
    rid, res = results[0]
    assert rid == 31
    assert res["src"] == "Image line" and res["dst"] == "Görsel"
    assert res["engine"] == "stubocr" and res["kind"] == "image"
    assert res["capture_png"] == ocr.pngs[-1]
    with Image.open(io.BytesIO(ocr.pngs[-1])) as decoded:
        assert decoded.size == (180, 90)
    assert chain.calls == [("Image line", "English", "Turkish", ["ctx"])]
    assert profile.region.as_tuple() == (100, 120, 300, 90)
    assert pipe._last is None

    # Corrupt image is reported through structured input error, no OCR call.
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    calls_before = len(ocr.pngs)
    worker.translateInput(32, _job(
        cfg, profile, kind="image", image_path=str(bad)))
    assert len(results) == 2
    err = results[1][1]
    assert err["title"] == "Image translation failed"
    assert "Unsupported or corrupt image" in err["error"]
    assert len(ocr.pngs) == calls_before


def test_worker_oneshot_cancel_during_ocr_or_translate_emits_nothing():
    release = Event()
    ocr = FixedOcr("Cancel line")
    chain = FakeChain(dst="İptal", release=release)
    pipe, cfg, profile = _make_pipeline(ocr=ocr, chain=chain)
    worker, results = _worker(pipe)
    cropped = _png_bytes(Image.new("RGB", (40, 30), (5, 6, 7)))

    class FakeCapture:
        def grab(self, prof, portal_frame=None):
            return CaptureResult(cropped, "fakecap", 40, 30, 1)

    worker.capture = FakeCapture()
    cancel = InputCancellation()
    job = _job(cfg, profile, kind="region", rect=[1, 2, 40, 30],
               cancel=cancel)
    thread = Thread(target=worker.translateInput, args=(41, job))
    thread.start()
    assert chain.started.wait(2.0)
    cancel.set()
    release.set()
    thread.join(timeout=3.0)
    assert not thread.is_alive()
    assert results == []
    assert pipe._last is None


# -- safe image decoding ------------------------------------------------------

def test_image_loader_size_and_format_guards(tmp_path):
    src = Image.new("RGBA", (8, 6), (10, 20, 30, 40))
    p = tmp_path / "tiny.png"
    src.save(p)
    loaded = load_image_file(p)
    with Image.open(io.BytesIO(loaded)) as out:
        assert out.size == (8, 6) and out.mode in ("RGBA", "RGB", "L")
    with pytest.raises(ValueError, match="too large"):
        load_image_file(p, max_bytes=10)
    with pytest.raises(ValueError, match="dimensions are too large"):
        load_image_file(p, max_pixels=10)
    txt = tmp_path / "notimage.txt"
    txt.write_text("hello", encoding="utf-8")
    assert is_image_path(p) and not is_image_path(txt)
    with pytest.raises(ValueError, match="Unsupported image type"):
        load_image_file(txt)
    with pytest.raises(FileNotFoundError):
        load_image_file(tmp_path / "missing.png")
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"nope")
    with pytest.raises(ValueError, match="Unsupported or corrupt image"):
        load_image_file(bad)
    with pytest.raises(ValueError, match="empty"):
        image_bytes_to_png(b"")


# -- controller integration ---------------------------------------------------

class _FakeWorkerPipeline:
    instances: ClassVar[list] = []

    def __init__(self, cfg, profile):
        self.cfg = cfg
        self.profile = profile
        self.calls: list[dict] = []
        self._last = None
        self.chain = SimpleNamespace()
        type(self).instances.append(self)

    def reconfigure(self, cfg, profile):
        self.cfg = cfg
        self.profile = profile
        self._last = None
        return False

    def warmup(self):
        return True

    def run(self, *args, **kwargs):
        raise AssertionError("one-shot must not use the live capture run()")

    def run_oneshot(self, png, context=None, *, capture_backend="image",
                    capture_ms=0, on_stage=None):
        if on_stage:
            on_stage("ocr")
        self.calls.append({
            "png": png, "context": list(context or []),
            "backend": capture_backend, "capture_ms": capture_ms,
        })
        with Image.open(io.BytesIO(png)) as im:
            w, h = im.size
        is_image = capture_backend == "image"
        src = "Image line" if is_image else "Area line"
        dst = "Görsel çevirisi" if is_image else "Alan çevirisi"
        res = PipelineResult(
            src=src, dst=dst, provider="stub", detected_lang="English",
            ocr_engine="stubocr", confidence=0.77,
            boxes=[(1.0, 2.0, 30.0, 12.0)],
            capture_backend=capture_backend,
            capture_width=w, capture_height=h,
            timings={"ocr": 1, "translate": 1, "total": 2}, png=png)
        return res


class _FakeCaptureService:
    calls: ClassVar[list] = []

    def __init__(self, wayland=None):
        self.backend = "auto"

    def grab(self, profile, portal_frame=None):
        type(self).calls.append((
            profile.region.as_tuple(), bool(profile.region_window_local),
            portal_frame))
        return CaptureResult(_FAKE_CROP_PNG, "fakecap", 64, 48, 4)


_FAKE_CROP_PNG = _png_bytes(Image.new("RGB", (64, 48), (30, 40, 50)))


class _FakeOverlay:
    def __init__(self):
        self.shown: list[tuple] = []

    def show_text(self, src, dst, provider=""):
        self.shown.append((src, dst, provider))

    def show_error(self, src, message):
        self.shown.append((src, message, "err"))

    def hide(self):
        pass


def test_controller_oneshot_region_and_image_preserve_profile_and_route_result(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import crescent.ui.worker as worker_module

    monkeypatch.setattr(worker_module, "TranslationPipeline",
                        _FakeWorkerPipeline)
    monkeypatch.setattr(worker_module, "CaptureService", _FakeCaptureService)
    _FakeWorkerPipeline.instances.clear()
    _FakeCaptureService.calls.clear()

    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    try:
        ctrl.cfg.src_lang = "English"
        ctrl.cfg.dst_lang = "Turkish"
        ctrl.cfg.auto_detect_lang = False
        ctrl.profile.region = Region(100, 150, 200, 100)
        ctrl.profile.save()
        profile_path = ctrl.profile.path()
        before_profile = profile_path.read_bytes()
        overlay = _FakeOverlay()
        ctrl.overlay = overlay

        ctrl.translateRegion((10, 20, 60, 40))
        assert ctrl.busy and ctrl.stage == "ocr"
        wait_until(lambda: not ctrl.busy)
        assert ctrl.profile.region.as_tuple() == (100, 150, 200, 100)
        assert profile_path.read_bytes() == before_profile
        assert ctrl.lastSrc == "Area line"
        assert ctrl.lastDst == "Alan çevirisi"
        assert ctrl.lastProvider == "stub"
        assert ctrl.lastConfidence == pytest.approx(0.77)
        assert ctrl.historyModel.count == 1
        entry = ctrl.history_model.entryAt(0)
        assert entry.src == "Area line" and entry.ocr_engine == "stubocr"
        assert ctrl._ocr_boxes and ctrl._ocr_boxes[0]["w"] == 30.0
        assert overlay.shown[-1] == ("Area line", "Alan çevirisi", "stub")
        assert ctrl._last_capture_png == _FAKE_CROP_PNG
        assert _FakeCaptureService.calls[-1][0] == (10, 20, 60, 40)
        assert _FakeCaptureService.calls[-1][1] is False
        pipe = _FakeWorkerPipeline.instances[-1]
        assert pipe.calls[-1]["backend"] == "fakecap"
        assert pipe.calls[-1]["capture_ms"] == 4

        img = Image.new("RGB", (120, 80), (240, 240, 240))
        ImageDraw.Draw(img).rectangle((10, 20, 110, 60), fill=(20, 20, 20))
        img_path = tmp_path / "shot.png"
        img.save(img_path)
        # translateFile routes image extensions to the one-shot image job.
        ctrl.translateFile(str(img_path))
        wait_until(lambda: not ctrl.busy)
        assert ctrl.profile.region.as_tuple() == (100, 150, 200, 100)
        assert profile_path.read_bytes() == before_profile
        assert len(pipe.calls) == 2
        assert pipe.calls[-1]["backend"] == "image"
        with Image.open(io.BytesIO(pipe.calls[-1]["png"])) as decoded:
            assert decoded.size == (120, 80)
        assert ctrl.lastSrc == "Image line"
        assert ctrl.lastDst == "Görsel çevirisi"
        assert ctrl.historyModel.count == 2
        assert ctrl._last_capture_png == pipe.calls[-1]["png"]
        assert overlay.shown[-1] == ("Image line", "Görsel çevirisi", "stub")

        errors: list[tuple[str, str]] = []
        ctrl.errorRaised.connect(lambda title, msg: errors.append((title, msg)))
        bad = tmp_path / "bad.png"
        bad.write_bytes(b"not an image")
        ctrl.translateImage(str(bad))
        wait_until(lambda: not ctrl.busy)
        assert ctrl.historyModel.count == 2
        assert "Unsupported or corrupt image" in ctrl.errorText
        assert errors and errors[-1][0] == "Image translation failed"
        assert ctrl.profile.region.as_tuple() == (100, 150, 200, 100)
        assert profile_path.read_bytes() == before_profile
    finally:
        ctrl.shutdown()


def test_controller_stale_cancel_drop_and_shutdown_guards(qapp, tmp_path,
                                                          monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from PySide6.QtCore import QUrl

    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    ctrl.processRequested.disconnect()
    ctrl.inputRequested.disconnect()
    jobs: list[tuple[int, dict]] = []
    ctrl.inputRequested.connect(lambda rid, job: jobs.append((rid, job)))
    try:
        ctrl.profile.region = Region(5, 6, 70, 80)
        ctrl.profile.save()
        profile_path = ctrl.profile.path()
        before_profile = profile_path.read_bytes()

        img = tmp_path / "drop.png"
        Image.new("RGB", (20, 20), (200, 200, 200)).save(img)
        ctrl.handleDroppedUrls([QUrl.fromLocalFile(str(img))])
        assert len(jobs) == 1
        rid, job = jobs[-1]
        assert job["kind"] == "image" and job["image_path"] == str(img)
        assert ctrl.busy and ctrl.stage == "ocr"
        assert ctrl.profile.region.as_tuple() == (5, 6, 70, 80)

        cancel = ctrl._input_cancel
        ctrl.saveSettings()
        assert cancel.is_set() and not ctrl.busy and ctrl.stage == "idle"
        ctrl._on_input_result(rid, {
            "src": "old", "dst": "stale", "provider": "x",
            "engine": "stubocr", "src_lang": "English", "ocr": True})
        assert ctrl.lastSrc == "" and ctrl.historyModel.count == 0

        ctrl.translateRegion((1, 2, 40, 30))
        rid2, _job2 = jobs[-1]
        cancel2 = ctrl._input_cancel
        ctrl.pause()
        assert cancel2.is_set() and not ctrl.busy
        ctrl._on_input_result(rid2, {
            "src": "old2", "dst": "stale2", "provider": "x",
            "engine": "stubocr", "src_lang": "English", "ocr": True})
        assert ctrl.lastDst == "" and ctrl.historyModel.count == 0

        notes: list[str] = []
        ctrl.toastRequested.connect(notes.append)
        ctrl.handleDroppedUrls([])
        assert notes and "Drop an image" in notes[-1] and len(jobs) == 2

        import crescent.ui.selector as selector_module
        monkeypatch.setattr(selector_module.RegionDialog, "pick",
                            lambda self: (11, 22, 55, 44))
        ctrl.translateRegionDialog()
        rid_reg, job_reg = jobs[-1]
        assert job_reg["kind"] == "region"
        assert job_reg["rect"] == [11, 22, 55, 44]
        assert ctrl.profile.region.as_tuple() == (5, 6, 70, 80)
        assert profile_path.read_bytes() == before_profile
        cancel_reg = ctrl._input_cancel
        ctrl.pause()
        assert cancel_reg.is_set() and not ctrl.busy
        ctrl._on_input_result(rid_reg, {
            "src": "oldreg", "dst": "stale-reg", "provider": "x",
            "engine": "stubocr", "src_lang": "English", "ocr": True})
        assert ctrl.lastDst == "" and ctrl.historyModel.count == 0

        ctrl.translateImage(str(img))
        rid3, _job3 = jobs[-1]
        cancel3 = ctrl._input_cancel
        ctrl.shutdown()
        assert cancel3.is_set() and ctrl._shutdown_done
        ctrl._on_input_result(rid3, {
            "src": "old3", "dst": "stale3", "provider": "x",
            "engine": "stubocr", "src_lang": "English", "ocr": True})
        assert ctrl.lastDst == "" and ctrl.historyModel.count == 0
        assert ctrl.profile.region.as_tuple() == (5, 6, 70, 80)
        assert profile_path.read_bytes() == before_profile
    finally:
        ctrl.shutdown()


def test_oneshot_ui_entrypoints_and_drop_area_present():
    import crescent.ui.controller as ctrl_mod

    meta = ctrl_mod.AppController.staticMetaObject
    sigs = []
    for i in range(meta.methodCount()):
        m = meta.method(i)
        sigs.append(bytes(m.methodSignature()).decode())
    for name in ("translateRegion", "translateRegionDialog",
                 "translateScreenRegion", "translateImage",
                 "translateImageDialog", "handleDroppedUrls"):
        assert any(s.startswith(f"{name}(") for s in sigs), (name, sigs)
    qml_dir = Path(ctrl_mod.__file__).parent / "qml"
    main = (qml_dir / "Main.qml").read_text(encoding="utf-8")
    assert 'objectName: "fileDropArea"' in main
    assert "DropArea" in main and "handleDroppedUrls" in main
    console = (qml_dir / "pages" / "ConsolePage.qml").read_text(
        encoding="utf-8")
    assert "translateRegionDialog()" in console
    assert "translateImageDialog()" in console
