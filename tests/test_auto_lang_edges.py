from crescent.config import AppConfig, Profile, Region


def _profile(**kwargs):
    return Profile(name="t", region=Region(0, 0, 100, 50), **kwargs)


def test_resolve_auto_setting_guesses():
    cfg = AppConfig(src_lang="auto", auto_detect_lang=False)
    src, detected = cfg.resolve_src_lang(_profile(), "Hello world, this is English")
    assert src == "English"
    assert detected == "English"


def test_resolve_fixed_without_autodetect_stays():
    cfg = AppConfig(src_lang="Japanese", auto_detect_lang=False)
    src, detected = cfg.resolve_src_lang(_profile(), "Hello world, this is English")
    assert src == "Japanese"
    assert detected == ""


def test_resolve_profile_auto_overrides_global_fixed():
    cfg = AppConfig(src_lang="Japanese", auto_detect_lang=False)
    src, detected = cfg.resolve_src_lang(
        _profile(src_lang="auto"), "I love Hyprland desu")
    assert src == "English"
    assert detected == "English"


def test_resolve_global_autodetect_still_guesses():
    cfg = AppConfig(src_lang="Japanese", auto_detect_lang=True)
    src, detected = cfg.resolve_src_lang(_profile(), "Hello world, this is English")
    assert src == "English"
    assert detected == "English"


def test_resolve_ambiguous_latin_tie_falls_back_to_configured():
    cfg = AppConfig(src_lang="Japanese", auto_detect_lang=True)
    assert cfg.resolve_src_lang(_profile(), "a a") == ("Japanese", "")


def test_resolve_empty_source_depends_on_autodetect():
    cfg_off = AppConfig(src_lang="", auto_detect_lang=False)
    assert cfg_off.resolve_src_lang(_profile(), "Hello world") == ("", "")
    cfg_on = AppConfig(src_lang="", auto_detect_lang=True)
    assert cfg_on.resolve_src_lang(_profile(), "Hello world") == (
        "English", "English")


def test_pipeline_sets_detected_lang():
    from crescent.ocr.pipeline import OcrResult
    from crescent.pipeline import TranslationPipeline
    from crescent.translate.base import TranslateResult, Translator

    class FakeOcr:
        engine_name = "rapid"

        def run(self, png):
            return OcrResult(["Hello world"], "Hello world", "rapid", [], 0.9, {})

    class Echo(Translator):
        name = "echo"

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult(f"{src}:{text}", self.name)

    cfg = AppConfig(translators=["echo"], src_lang="auto", dst_lang="French",
                    auto_detect_lang=False)
    prof = _profile()
    pipe = TranslationPipeline.__new__(TranslationPipeline)
    pipe.cfg = cfg
    pipe.profile = prof
    pipe.ocr = FakeOcr()
    pipe._english_ocr = None

    from crescent.translate.chain import TranslatorChain
    pipe.chain = TranslatorChain([Echo()], use_cache=False)
    pipe._last = None
    res = pipe.run(b"png", [])
    assert res.src == "Hello world"
    assert res.dst.startswith("English:")
    assert res.detected_lang == "English"


def test_pipeline_fixed_src_has_no_detected_label():
    from crescent.ocr.pipeline import OcrResult
    from crescent.pipeline import TranslationPipeline
    from crescent.translate.base import TranslateResult, Translator

    class FakeOcr:
        engine_name = "rapid"

        def run(self, png):
            return OcrResult(["Hello world"], "Hello world", "rapid", [], 0.9, {})

    class Echo(Translator):
        name = "echo"

        def translate(self, text, src="Japanese", dst="English", context=None):
            return TranslateResult(text, self.name)

    cfg = AppConfig(translators=["echo"], src_lang="Japanese", auto_detect_lang=False)
    pipe = TranslationPipeline.__new__(TranslationPipeline)
    pipe.cfg = cfg
    pipe.profile = _profile()
    pipe.ocr = FakeOcr()
    pipe._english_ocr = None
    from crescent.translate.chain import TranslatorChain
    pipe.chain = TranslatorChain([Echo()], use_cache=False)
    pipe._last = None
    res = pipe.run(b"png", [])
    assert res.detected_lang == ""


def test_overlay_payload_has_show_edges(monkeypatch):
    from crescent.ui.overlay_layer import LayerOverlay

    sent = []
    ov = LayerOverlay()
    monkeypatch.setattr(ov, "_send", sent.append)
    ov.show_text("a", "b")
    assert sent[-1]["show_edges"] is False
    ov.set_show_edges(True)
    assert sent[-1]["show_edges"] is True


def test_config_overlay_show_edges_default():
    assert AppConfig().overlay_show_edges is False
