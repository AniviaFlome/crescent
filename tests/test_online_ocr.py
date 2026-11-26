"""Online OCR engines: request building, response parsing, fail-soft."""
import io
import json

from PIL import Image

from crescent.config import AppConfig, Profile, Region
from crescent.ocr.online import GoogleVisionEngine, OcrSpaceEngine, _multipart
from crescent.ocr.pipeline import OcrPipeline


def _png(width: int = 8, height: int = 4) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (12, 34, 56)).save(buf, format="PNG")
    return buf.getvalue()


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _patch_urlopen(monkeypatch, payload: dict) -> dict:
    captured: dict = {}

    def fake_urlopen(req, timeout=None):
        captured["req"] = req
        captured["timeout"] = timeout
        return _FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr("crescent.ocr.online.urllib.request.urlopen",
                        fake_urlopen)
    return captured


def test_multipart_encodes_fields_and_file():
    body = _multipart({"apikey": "KEY", "language": "jpn"},
                      boundary="crescent-ocr-boundary")
    assert body.startswith(b"--crescent-ocr-boundary\r\n")
    assert b'name="apikey"' in body and b"KEY" in body
    assert b'name="language"' in body and b"jpn" in body
    assert body.endswith(b"--crescent-ocr-boundary--\r\n")


def test_ocrspace_parses_lines_and_sends_key_and_image(monkeypatch):
    payload = {"IsErroredOnProcessing": False, "OCRExitCode": 1,
               "ParsedResults": [
                   {"ParsedText": "異議あり!\r\nこの法廷は最高だ。"}]}
    captured = _patch_urlopen(monkeypatch, payload)
    eng = OcrSpaceEngine(api_key="KEY", src_lang="Japanese")
    lines, boxes, conf = eng.recognize(_png())
    assert lines == ["異議あり!", "この法廷は最高だ。"]
    assert boxes == [] and conf == 0.0
    body = captured["req"].data
    assert b"KEY" in body
    assert b"data:image/png;base64," in body
    # language follows the configured source language
    assert b"jpn" in body


def test_ocrspace_lang_mapping():
    eng = OcrSpaceEngine(api_key="K", src_lang="Korean")
    assert eng.lang_code == "kor"
    eng = OcrSpaceEngine(api_key="K", src_lang="Turkish")
    assert eng.lang_code == "tur"


def test_ocrspace_error_payload_returns_empty(monkeypatch):
    _patch_urlopen(monkeypatch, {"IsErroredOnProcessing": True,
                                 "OCRExitCode": 99, "ErrorMessage": ["nope"]})
    eng = OcrSpaceEngine(api_key="KEY")
    assert eng.recognize(_png()) == ([], [], 0.0)


def test_ocrspace_http_error_returns_empty(monkeypatch):
    def boom(req, timeout=None):
        raise OSError("network down")

    monkeypatch.setattr("crescent.ocr.online.urllib.request.urlopen", boom)
    assert OcrSpaceEngine(api_key="KEY").recognize(_png()) == ([], [], 0.0)


def test_online_engines_without_key_are_unavailable():
    assert OcrSpaceEngine(api_key="").available() is False
    assert OcrSpaceEngine(api_key="").recognize(_png()) == ([], [], 0.0)
    assert GoogleVisionEngine(api_key="").available() is False
    assert GoogleVisionEngine(api_key="").recognize(_png()) == ([], [], 0.0)


def test_gvision_parses_text_and_maps_block_box(monkeypatch):
    payload = {"responses": [{
        "fullTextAnnotation": {"text": "Objection!\nHold it."},
        "textAnnotations": [{"description": "Objection! Hold it.", "boundingPoly": {
            "vertices": [{"x": 10, "y": 20}, {"x": 130, "y": 20},
                         {"x": 130, "y": 64}, {"x": 10, "y": 64}]}}],
    }]}
    captured = _patch_urlopen(monkeypatch, payload)
    eng = GoogleVisionEngine(api_key="KEY")
    lines, boxes, conf = eng.recognize(_png())
    assert lines == ["Objection!", "Hold it."]
    assert boxes == [(10.0, 20.0, 120.0, 44.0)]
    assert conf == 0.0
    assert b"TEXT_DETECTION" in captured["req"].data
    assert b"images:annotate" in captured["req"].full_url.encode()
    assert b"KEY" not in captured["req"].full_url.encode()
    assert captured["req"].get_header("X-goog-api-key") == "KEY"


def test_gvision_api_error_returns_empty(monkeypatch):
    _patch_urlopen(monkeypatch, {"responses": [
        {"error": {"message": "API key not valid"}}]})
    assert GoogleVisionEngine(api_key="BAD").recognize(_png()) == ([], [], 0.0)


def test_gvision_empty_response_returns_empty(monkeypatch):
    _patch_urlopen(monkeypatch, {"responses": []})
    assert GoogleVisionEngine(api_key="KEY").recognize(_png()) == ([], [], 0.0)


class _FakeOnline:
    def __init__(self, text: str):
        self.text = text
        self.calls: list[bytes] = []

    def recognize(self, png: bytes):
        self.calls.append(png)
        return ([self.text], [(0.0, 0.0, 50.0, 20.0)], 0.0)


def test_ocr_pipeline_dispatches_online_modes():
    png = _png(40, 20)
    for mode, attr in (("ocrspace", "ocrspace"), ("gvision", "gvision")):
        eng = _FakeOnline("異議あり!")
        res = OcrPipeline(mode=mode, **{attr: eng}).run(png)
        assert res.text == "異議あり!"
        assert res.engine == mode
        assert res.boxes == [(0.0, 0.0, 50.0, 20.0)]
        # The engine gets the original PNG, not a downscaled array.
        assert eng.calls == [png]
        assert res.stage_ms["online"] >= 0


def test_ocr_pipeline_online_mode_without_engine_is_empty():
    res = OcrPipeline(mode="ocrspace").run(_png())
    assert res.text == "" and res.engine == "ocrspace"
    assert res.raw_lines == []


def test_build_ocr_wires_online_engines_from_config():
    from crescent.pipeline import TranslationPipeline

    class _Chain:
        def translate(self, text, src="Japanese", dst="English", context=None):
            from crescent.translate.base import TranslateResult
            from crescent.translate.chain import ChainResult
            return ChainResult(TranslateResult("x", "stub"), [], [], total_ms=1)

    cfg = AppConfig(ocr_engine="ocrspace", ocrspace_api_key="K",
                    src_lang="Japanese", auto_detect_lang=False)
    pipe = TranslationPipeline(
        cfg, Profile(name="t", region=Region(0, 0, 10, 10)), chain=_Chain())
    assert pipe.ocr.mode == "ocrspace"
    assert pipe.ocr.ocrspace.api_key == "K"
    assert pipe.ocr.ocrspace.lang_code == "jpn"
    assert pipe.ocr.gvision is None

    cfg2 = AppConfig(ocr_engine="gvision", gvision_api_key="G",
                     src_lang="English", auto_detect_lang=False)
    pipe2 = TranslationPipeline(
        cfg2, Profile(name="t", region=Region(0, 0, 10, 10)), chain=_Chain())
    assert pipe2.ocr.mode == "gvision"
    assert pipe2.ocr.gvision.api_key == "G"
    assert pipe2.ocr.ocrspace is None


def test_online_keyless_engine_yields_skipped_pipeline_result():
    """A keyless setup must behave like 'no text found', not an error."""
    from crescent.pipeline import TranslationPipeline

    class _Chain:
        def __init__(self):
            self.calls = 0

        def translate(self, *a, **k):
            self.calls += 1
            raise AssertionError("empty OCR must never reach the chain")

    cfg = AppConfig(ocr_engine="ocrspace", ocrspace_api_key="",
                    src_lang="Japanese", auto_detect_lang=False)
    chain = _Chain()
    pipe = TranslationPipeline(
        cfg, Profile(name="t", region=Region(0, 0, 10, 10)), chain=chain)
    result = pipe.run(_png(40, 20))
    assert result.skipped is True
    assert result.src == "" and result.dst == ""
    assert chain.calls == 0
