"""OCR fast path: preprocess sizing, array handoff, warmup safety."""
import io
import itertools

import pytest

from crescent.config import AppConfig, Profile, Region
from crescent.ocr.pipeline import OcrPipeline, OcrResult
from crescent.ocr.preprocess import preprocess_array, preprocess_for_ocr
from crescent.ocr.rapid import RapidOcrEngine, _plan_chunks, _stitch_text
from crescent.translate.base import TranslateResult
from crescent.translate.chain import ChainResult


def _png(width: int, height: int) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), (240, 240, 235)).save(buf, format="PNG")
    return buf.getvalue()


def test_preprocess_small_image_keeps_size():
    arr, orig = preprocess_array(_png(800, 200))
    assert orig == (800, 200)
    assert arr is not None and arr.shape == (200, 800, 3)


def test_preprocess_big_image_is_capped():
    arr, orig = preprocess_array(_png(2000, 100))
    assert orig == (2000, 100)
    assert arr is not None
    assert max(arr.shape[0], arr.shape[1]) <= 1280
    assert arr.shape[1] == 1280  # longest side scaled to the cap


def test_preprocess_garbage_returns_none():
    arr, orig = preprocess_array(b"not a png")
    assert arr is None
    assert orig == (0, 0)


def test_preprocess_for_ocr_still_returns_png():
    out = preprocess_for_ocr(_png(800, 200))
    assert out[:8] == b"\x89PNG\r\n\x1a\n"


class _FakeRapid:
    def __init__(self):
        self.shapes: list = []

    def recognize_array(self, arr):
        self.shapes.append(tuple(arr.shape))
        h, w = arr.shape[0], arr.shape[1]
        return ["テスト"], [(10.0, 10.0, w / 2, h / 2)], 0.9, {"det": 1.0, "rec": 2.0}

    def warmup(self):
        return True


def test_ocr_pipeline_uses_array_and_scales_boxes_to_original():
    pipeline = OcrPipeline(mode="rapid", rapid=_FakeRapid())
    res = pipeline.run(_png(2000, 100))
    assert isinstance(res, OcrResult)
    assert res.text == "テスト"
    assert res.engine == "rapid"
    # arr is capped at 1280 wide; boxes must map back to capture coords.
    assert pipeline.rapid.shapes[0] == (64, 1280, 3)
    x, _y, w, _h = res.boxes[0]
    assert x == pytest.approx(10.0 * 2000 / 1280)
    assert w == pytest.approx(640.0 * 2000 / 1280)
    assert res.stage_ms["det"] == 1.0
    assert res.stage_ms["rec"] == 2.0
    assert res.stage_ms["preprocess"] >= 0


def test_ocr_pipeline_warmup_delegates():
    assert OcrPipeline(mode="rapid", rapid=_FakeRapid()).warmup() is True


def test_ocr_pipeline_warmup_never_raises():
    class _Boom:
        def warmup(self):
            raise RuntimeError("nope")

    assert OcrPipeline(mode="rapid", rapid=_Boom()).warmup() is False


def test_rapid_warmup_false_when_unavailable(monkeypatch):
    eng = RapidOcrEngine()
    monkeypatch.setattr(eng, "available", lambda: False)
    assert eng.warmup() is False


def test_rapid_engine_defaults_skip_classifier():
    eng = RapidOcrEngine()
    assert eng.use_cls is False
    # Capped by default: ORT's spinning pool loses to contention past a
    # few cores.
    assert 1 <= eng.intra_op_num_threads <= 4
    assert eng.det_limit_type == "max"
    assert eng.det_limit_side_len == 960


def test_runtime_providers_lists_cpu_on_default_build():
    from crescent.ocr.rapid import runtime_providers
    providers = runtime_providers()
    assert "CPUExecutionProvider" in providers
    assert all(isinstance(p, str) for p in providers)


def test_use_cuda_degrades_without_provider(monkeypatch):
    monkeypatch.setattr("crescent.ocr.rapid._cuda_available", lambda: False)
    eng = RapidOcrEngine(use_cuda=True)
    assert eng.use_cuda is False
    assert "det_use_cuda" not in eng._kwargs(True)


def test_use_cuda_wires_all_three_sessions(monkeypatch):
    monkeypatch.setattr("crescent.ocr.rapid._cuda_available", lambda: True)
    eng = RapidOcrEngine(use_cuda=True)
    assert eng.use_cuda is True
    kw = eng._kwargs(True)
    assert kw["det_use_cuda"] is True
    assert kw["rec_use_cuda"] is True
    assert kw["cls_use_cuda"] is True


def test_build_ocr_passes_use_cuda_setting(monkeypatch):
    from crescent.pipeline import TranslationPipeline
    monkeypatch.setattr("crescent.ocr.rapid._cuda_available", lambda: True)
    monkeypatch.setattr("crescent.pipeline.prepare_rec_model",
                        lambda sel: (sel, None, None))
    cfg = AppConfig(ocr_use_cuda=True, src_lang="Japanese",
                    auto_detect_lang=False)
    pipeline = TranslationPipeline(
        cfg, Profile(name="t", region=Region(0, 0, 10, 10)),
        chain=_FakeChainForBuild())
    assert pipeline.ocr.rapid.use_cuda is True
    # And the flag clears again when the setting is off.
    cfg2 = AppConfig(ocr_use_cuda=False, src_lang="Japanese",
                    auto_detect_lang=False)
    pipeline2 = TranslationPipeline(
        cfg2, Profile(name="t", region=Region(0, 0, 10, 10)),
        chain=_FakeChainForBuild())
    assert pipeline2.ocr.rapid.use_cuda is False


def test_build_ocr_wires_speed_options(tmp_path):
    from crescent.pipeline import TranslationPipeline
    custom = tmp_path / "custom_rec.onnx"
    custom.write_bytes(b"fake")
    cfg = AppConfig(ocr_det_limit=736, ocr_threads=4, ocr_cls_enabled=True,
                    ocr_rec_model=str(custom), ocr_max_side=1000)
    pipeline = TranslationPipeline(cfg, Profile(name="t", region=Region(0, 0, 10, 10)))
    assert pipeline.ocr.max_side == 1000
    assert pipeline.ocr.rapid.use_cls is True
    assert pipeline.ocr.rapid.intra_op_num_threads == 4
    assert pipeline.ocr.rapid.det_limit_side_len == 736
    assert pipeline.ocr.rapid.rec_model_path == str(custom)
    assert pipeline.ocr.engine_name == "rapid-custom"


def test_build_ocr_auto_selects_english_for_latin(monkeypatch):
    from crescent.pipeline import TranslationPipeline
    monkeypatch.setattr("crescent.pipeline.prepare_rec_model",
                        lambda sel: (sel, "/m.onnx" if sel != "bundled" else None,
                                    "/d.txt" if sel != "bundled" else None))
    cfg = AppConfig(src_lang="English", auto_detect_lang=False)
    profile = Profile(name="t", region=Region(0, 0, 10, 10))
    pipeline = TranslationPipeline(cfg, profile, chain=_FakeChainForBuild())
    assert pipeline.ocr.engine_name == "rapid-en"
    assert pipeline.ocr.rapid.split_wide_lines is True
    assert pipeline.ocr.rapid.rec_keys_path == "/d.txt"


def test_build_ocr_auto_selects_v5_for_japanese(monkeypatch):
    from crescent.pipeline import TranslationPipeline
    monkeypatch.setattr("crescent.pipeline.prepare_rec_model",
                        lambda sel: (sel, "/m.onnx" if sel != "bundled" else None,
                                     "/d.txt" if sel != "bundled" else None))
    cfg = AppConfig(src_lang="Japanese", auto_detect_lang=False)
    profile = Profile(name="t", region=Region(0, 0, 10, 10))
    pipeline = TranslationPipeline(cfg, profile, chain=_FakeChainForBuild())
    assert pipeline.ocr.engine_name == "rapid-v5"
    assert pipeline.ocr.rapid.split_wide_lines is False
    assert pipeline.ocr.rapid.rec_model_path == "/m.onnx"
    assert pipeline.ocr.rapid.rec_keys_path == "/d.txt"


def test_build_ocr_explicit_bundled_keeps_v4():
    from crescent.pipeline import TranslationPipeline
    cfg = AppConfig(ocr_rec_model="bundled", src_lang="Japanese",
                    auto_detect_lang=False)
    profile = Profile(name="t", region=Region(0, 0, 10, 10))
    pipeline = TranslationPipeline(cfg, profile, chain=_FakeChainForBuild())
    assert pipeline.ocr.engine_name == "rapid"
    assert pipeline.ocr.rapid.split_wide_lines is False
    assert pipeline.ocr.rapid.rec_model_path is None


class _FakeChainForBuild:
    def translate(self, text, src="Japanese", dst="English", context=None):
        return ChainResult(TranslateResult("x", "google"), [], [], total_ms=1)


def test_select_preset_mapping():
    from crescent.ocr.recmodels import select_preset
    assert select_preset("", "English") == "english"
    assert select_preset("auto", "French") == "english"
    assert select_preset("", "Japanese") == "v5"
    assert select_preset("", "Chinese (Simplified)") == "v5"
    assert select_preset("", "Chinese (Traditional)") == "v5"
    # Only the dedicated korean model reads hangul.
    assert select_preset("", "Korean") == "korean"
    assert select_preset("bundled", "English") == "bundled"
    assert select_preset("bundled", "Japanese") == "bundled"
    assert select_preset("english", "Japanese") == "english"
    assert select_preset("v5", "English") == "v5"
    assert select_preset("V5", "Korean") == "v5"
    for name in ("v5-server", "v6-small", "v6-medium", "korean"):
        assert select_preset(name, "Japanese") == name
        assert select_preset(name.upper(), "Korean") == name
    assert select_preset("ENGLISH", "Japanese") == "english"
    assert select_preset("/tmp/x.onnx", "Japanese") == "/tmp/x.onnx"
    assert select_preset("nonsense", "Japanese") == "nonsense"


def test_v5_preset_spec_is_sane():
    from crescent.ocr.recmodels import PRESETS, engine_name_for
    spec = PRESETS["v5"]
    assert spec["onnx_file"] == "PP-OCRv5_mobile_rec.onnx"
    assert spec["dict_file"] == "PP-OCRv5_rec_dict.txt"
    # Guardrails: a wrong or truncated download must fail validation and
    # fall back to the bundled model instead of misaligning the charset.
    assert spec["min_onnx_bytes"] >= 15_000_000
    assert spec["min_dict_lines"] == 18_383
    assert engine_name_for("v5") == "rapid-v5"


def test_all_preset_specs_have_guardrails():
    """Every preset needs download guardrails and a distinct cache file."""
    from crescent.ocr.recmodels import PRESETS, engine_name_for
    onnx_files: set[str] = set()
    dict_owners: dict[str, str] = {}
    for name, spec in PRESETS.items():
        assert spec["min_onnx_bytes"] >= 1_000_000, name
        assert spec["min_dict_lines"] >= 100, name
        assert spec["onnx_file"] not in onnx_files, name
        owner = dict_owners.get(spec["dict_file"])
        if owner is None:
            dict_owners[spec["dict_file"]] = name
        else:
            # Only same-charset siblings may share a dict file.
            assert (owner, name) in {("v5", "v5-server"),
                                     ("v6-small", "v6-medium")}, name
        onnx_files.add(spec["onnx_file"])
        assert engine_name_for(name).startswith("rapid-"), name


def test_all_presets_pin_model_and_dict_sha256_hashes():
    import re

    from crescent.ocr.recmodels import PRESETS
    for name, spec in PRESETS.items():
        for field in ("onnx_sha256", "dict_sha256"):
            value = spec[field]
            assert re.fullmatch(r"[0-9a-f]{64}", value), (name, field, value)
    # Shared dictionaries must pin the same hash across sibling presets.
    assert PRESETS["v5"]["dict_sha256"] == PRESETS["v5-server"]["dict_sha256"]
    assert PRESETS["v6-small"]["dict_sha256"] == PRESETS["v6-medium"]["dict_sha256"]
    assert len({spec["onnx_sha256"] for spec in PRESETS.values()}) == len(PRESETS)


def test_recmodels_fetch_rejects_sha256_mismatch_and_accepts_match(tmp_path):
    import hashlib

    from crescent.ocr import recmodels

    payload = b"model-bytes" * 100
    src = tmp_path / "model.onnx"
    src.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()

    bad = tmp_path / "bad.onnx"
    assert recmodels._fetch(src.as_uri(), bad, 10,
                            expected_sha256="0" * 64) is False
    assert not bad.exists()
    assert not (tmp_path / "bad.onnx.part").exists()

    good = tmp_path / "good.onnx"
    assert recmodels._fetch(src.as_uri(), good, 10,
                            expected_sha256=digest) is True
    assert good.read_bytes() == payload


def test_recmodels_cached_files_must_match_pinned_hash(tmp_path):
    import hashlib

    from crescent.ocr import recmodels

    model = tmp_path / "m.onnx"
    model.write_bytes(b"x" * 100)
    digest = hashlib.sha256(b"x" * 100).hexdigest()
    assert recmodels._valid(model, 50, digest) is True
    assert recmodels._valid(model, 50, "f" * 64) is False

    dictionary = tmp_path / "d.txt"
    dictionary.write_text("\n".join(f"c{i}" for i in range(20)), encoding="utf-8")
    d_digest = hashlib.sha256(dictionary.read_bytes()).hexdigest()
    assert recmodels._valid_dict(dictionary, 20, d_digest) is True
    assert recmodels._valid_dict(dictionary, 20, "0" * 64) is False


def test_ensure_preset_rejects_hash_mismatch_and_redownloads(tmp_path, monkeypatch):
    import hashlib

    from crescent.ocr import recmodels

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    onnx_bytes = b"m" * 100
    src_onnx = tmp_path / "src.onnx"
    src_onnx.write_bytes(onnx_bytes)
    src_dict = tmp_path / "src.txt"
    src_dict.write_text("a\n" * 40, encoding="utf-8")
    spec = {
        "onnx_url": src_onnx.as_uri(),
        "dict_url": src_dict.as_uri(),
        "onnx_file": "pinned.onnx",
        "dict_file": "pinned.txt",
        "onnx_sha256": "0" * 64,
        "dict_sha256": "0" * 64,
        "tag": "pinned",
        "min_onnx_bytes": 50,
        "min_dict_lines": 5,
    }
    monkeypatch.setitem(recmodels.PRESETS, "pinned", spec)
    cache = tmp_path / "crescent" / "models"

    assert recmodels.ensure_preset("pinned") is None
    assert not (cache / "pinned.onnx").exists()

    spec["onnx_sha256"] = hashlib.sha256(onnx_bytes).hexdigest()
    spec["dict_sha256"] = hashlib.sha256(src_dict.read_bytes()).hexdigest()
    got = recmodels.ensure_preset("pinned")
    assert got is not None
    assert got[0].read_bytes() == onnx_bytes
    assert got[1].read_text(encoding="utf-8") == "a\n" * 40

    # A tampered cache file (same size, wrong bytes) is rejected and replaced.
    got[0].write_bytes(b"z" * 100)
    again = recmodels.ensure_preset("pinned")
    assert again is not None
    assert again[0].read_bytes() == onnx_bytes


def test_prepare_custom_path_and_sidecar(tmp_path):
    from crescent.ocr.recmodels import prepare_rec_model
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x" * 10)
    assert prepare_rec_model(str(model)) == ("custom", str(model), None)
    sidecar = tmp_path / "m.txt"
    sidecar.write_text("a\n \n", encoding="utf-8")
    assert prepare_rec_model(str(model)) == ("custom", str(model), str(sidecar))
    assert prepare_rec_model(str(tmp_path / "missing.onnx")) == ("bundled", None, None)
    assert prepare_rec_model("nonsense") == ("bundled", None, None)


def test_plan_chunks_passthrough_narrow():
    assert _plan_chunks(10, 200, 30, 6.0, 0.2) == [(10, 200)]


def test_plan_chunks_drops_slivers():
    import numpy as np
    # Gap near 300 pulls two grid points together -> sliver must merge.
    ink = np.full(811, 200.0, dtype=np.float32)
    ink[295:305] = 5.0
    ink[305:315] = 5.0
    spans = _plan_chunks(11, 820, 29, 6.0, 0.2, ink)
    assert all(x1 - x0 >= 3 * 29 - 1 for x0, x1 in spans)
    assert spans[0][0] == 11
    assert spans[-1][1] == 820


def test_plan_chunks_snaps_to_whitespace():
    import numpy as np
    # Fake ink: text bars with a clear gap around column 300.
    ink = np.full(620, 200.0, dtype=np.float32)
    ink[290:320] = 5.0
    spans = _plan_chunks(10, 620, 30, 6.0, 0.2, ink)
    assert len(spans) >= 2
    bounds = [s[0] for s in spans[1:]]
    assert any(280 <= b <= 330 for b in bounds)


def test_plan_chunks_grid_without_ink():
    spans = _plan_chunks(10, 620, 30, 6.0, 0.2, None)
    assert spans[0][0] == 10
    assert spans[-1][1] == 620


def test_plan_chunks_covers_with_overlap():
    spans = _plan_chunks(0, 620, 30, 6.0, 0.2)
    assert len(spans) >= 3
    assert spans[0][0] == 0
    assert spans[-1][1] == 620
    for (a0, a1), (b0, _) in itertools.pairwise(spans):
        assert b0 < a1  # overlap
    assert all(x1 - x0 <= 30 * 6.0 * 1.3 for x0, x1 in spans)


def test_stitch_text_word_overlap():
    assert _stitch_text("disable infernal spawns in the",
                        "in the EEC settings.") == "disable infernal spawns in the EEC settings."
    assert _stitch_text("hello world", "brand new") == "hello world brand new"
    assert _stitch_text("", "abc") == "abc"


def test_stitch_text_repairs_cut_words():
    # Left chunk truncated "good" -> "go", right chunk misread the cut.
    assert _stitch_text("It's always go", "s good practice") == "It's always good practice"
    # Ghost fragment from a cut glyph at the head of the right chunk.
    assert _stitch_text("if the mob has", "b has \"Always\"") == "if the mob has \"Always\""
    # Partial tail overlap still merges instead of duplicating.
    assert _stitch_text("spawns in the", "the EEC") == "spawns in the EEC"


def test_stitch_text_fragment_aware_trims():
    # Head word duplicates the tail of the previous chunk's word...
    assert _stitch_text('as "Always spawns int', 'ns infernal" or') == 'as "Always spawns infernal" or'
    # ...and the corrupt tail fragment is dropped for the clean head word.
    assert _stitch_text("on. The former will alv", "will always run slower") == "on. The former will always run slower"
    # Clean seams never lose words, even with shared prefixes.
    assert _stitch_text("go to the", "then go") == "go to the then go"


class _FakeDetRec:
    """Stand-in for the RapidOCR engine object in split-path tests."""

    def __init__(self, boxes, texts):
        self._boxes = boxes
        self._texts = texts
        self.text_score = 0.5
        self.rec_calls = []

    def preprocess(self, arr):
        return arr, 1.0, 1.0

    def maybe_add_letterbox(self, img, op_record):
        return img, op_record

    def auto_text_det(self, img):
        import numpy as np
        return [np.array(b, dtype=np.float32) for b in self._boxes], 0.01

    def _get_origin_points(self, dt_boxes, op_record, raw_h, raw_w):
        import numpy as np
        return np.array(dt_boxes)

    def text_rec(self, crops):
        self.rec_calls.append(list(crops))
        return ([(t, 0.9) for t in self._texts], 0.02)


def test_split_path_stitches_wide_box_chunks():
    import numpy as np
    fake = _FakeDetRec(
        boxes=[[[10, 8], [620, 8], [620, 38], [10, 38]]],
        texts=["It's always good practice to",
               "practice to disable infernal",
               "disable infernal spawns in the",
               "spawns in the EEC settings."],
    )
    eng = RapidOcrEngine(split_wide_lines=True)
    arr = np.zeros((150, 641, 3), dtype=np.uint8)
    lines, boxes, conf, stages = eng._recognize_split(arr, _engine=fake)
    assert lines == ["It's always good practice to disable infernal spawns in the EEC settings."]
    assert boxes == [(10.0, 8.0, 610.0, 30.0)]
    assert conf == pytest.approx(0.9)
    assert set(stages) == {"det", "rec"}
    assert len(fake.rec_calls[0]) == 4  # four chunks, one rec batch


def test_split_path_keeps_narrow_boxes_whole():
    import numpy as np
    fake = _FakeDetRec(
        boxes=[[[10, 8], [200, 8], [200, 38], [10, 38]]],
        texts=["short line"],
    )
    eng = RapidOcrEngine(split_wide_lines=True)
    arr = np.zeros((150, 641, 3), dtype=np.uint8)
    lines, _boxes, _conf, _stages = eng._recognize_split(arr, _engine=fake)
    assert lines == ["short line"]
    assert len(fake.rec_calls[0]) == 1


def test_split_path_no_boxes_returns_empty():
    import numpy as np
    fake = _FakeDetRec(boxes=[], texts=[])
    eng = RapidOcrEngine(split_wide_lines=True)
    arr = np.zeros((150, 641, 3), dtype=np.uint8)
    assert eng._recognize_split(arr, _engine=fake) == ([], [], 0.0, {"det": 10.0})


def test_split_failure_falls_back_to_single(monkeypatch):
    import numpy as np
    eng = RapidOcrEngine(split_wide_lines=True)
    monkeypatch.setattr(eng, "_recognize_split",
                        lambda arr, _engine=None: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(eng, "_recognize_single",
                        lambda arr: (["ok"], [(0, 0, 5, 5)], 1.0, {}))
    arr = np.zeros((150, 641, 3), dtype=np.uint8)
    assert eng.recognize_array(arr)[0] == ["ok"]
