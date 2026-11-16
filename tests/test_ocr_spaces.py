from crescent.textutils import looks_spaceless_english


def test_spaceless_english_detected():
    assert looks_spaceless_english(
        "DISCUSSION IloveHyprland evenwith theoccasional hiccups")
    assert looks_spaceless_english("TheonlytimeIhad tousesomething")
    assert looks_spaceless_english("abcdefghijklmnopqrstuvwxyz")


def test_normal_english_not_flagged():
    assert not looks_spaceless_english(
        "I love Hyprland even with the occasional hiccups that are fixed.")
    assert not looks_spaceless_english("Hello world")
    assert not looks_spaceless_english("short")


def test_japanese_not_flagged():
    assert not looks_spaceless_english("異議あり!この法廷は最高だ")
    assert not looks_spaceless_english("かんじ かな カナ")


def test_urls_not_flagged():
    assert not looks_spaceless_english("https://github.com/user/repo")
    assert not looks_spaceless_english("user@example.com")


def test_pipeline_retries_spaceless():
    from crescent.config import AppConfig, Profile
    from crescent.ocr.pipeline import OcrResult
    from crescent.pipeline import TranslationPipeline

    cfg = AppConfig(translators=["google"])
    prof = Profile(name="d")
    pipe = TranslationPipeline.__new__(TranslationPipeline)
    pipe.cfg = cfg
    pipe.profile = prof

    spaceless = OcrResult(["IloveHyprland"], "IloveHyprland", "rapid", [], 0.9, {})
    spaced = OcrResult(["I love Hyprland"], "I love Hyprland", "rapid-en", [], 0.95, {})

    class FakePrimary:
        engine_name = "rapid"

        def run(self, png):
            return spaceless

    class FakeEnglish:
        engine_name = "rapid-en"

        def run(self, png):
            return spaced

    pipe.ocr = FakePrimary()
    pipe._english_ocr = FakeEnglish()

    out = pipe._maybe_retry_english(b"png", spaceless)
    assert out.text == "I love Hyprland"
    assert out.engine == "rapid-en"


def test_pipeline_keeps_good_result():
    from crescent.config import AppConfig, Profile
    from crescent.ocr.pipeline import OcrResult
    from crescent.pipeline import TranslationPipeline

    cfg = AppConfig(translators=["google"])
    prof = Profile(name="d")
    pipe = TranslationPipeline.__new__(TranslationPipeline)
    pipe.cfg = cfg
    pipe.profile = prof

    good = OcrResult(["I love Hyprland"], "I love Hyprland", "rapid", [], 0.9, {})

    class FakePrimary:
        engine_name = "rapid"

    pipe.ocr = FakePrimary()
    pipe._english_ocr = None
    # Must not attempt any download: good text is not spaceless.
    out = pipe._maybe_retry_english(b"png", good)
    assert out is good


def test_pipeline_offline_keeps_original(monkeypatch):
    from crescent.config import AppConfig, Profile
    from crescent.ocr.pipeline import OcrResult
    from crescent.pipeline import TranslationPipeline

    cfg = AppConfig(translators=["google"])
    prof = Profile(name="d")
    pipe = TranslationPipeline.__new__(TranslationPipeline)
    pipe.cfg = cfg
    pipe.profile = prof

    spaceless = OcrResult(["IloveHyprland"], "IloveHyprland", "rapid", [], 0.9, {})

    class FakePrimary:
        engine_name = "rapid"

    pipe.ocr = FakePrimary()
    pipe._english_ocr = None
    monkeypatch.setattr(
        "crescent.ocr.recmodels.prepare_rec_model",
        lambda *a, **k: ("bundled", None, None))
    out = pipe._maybe_retry_english(b"png", spaceless)
    assert out is spaceless
