import json

import pytest

from crescent.translate.base import TranslateError
from crescent.translate.ollama import (OllamaGenericTranslator,
                                        OllamaTranslateGemmaTranslator,
                                        _post_generate,
                                        build_translategemma_prompt,
                                        is_translategemma)
from crescent.translate.chain import TranslatorChain


class _Resp:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode()

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_post_generate_strips_dst_prefix(monkeypatch):
    import urllib.request as U

    def fake_urlopen(req, timeout=None):
        return _Resp({"response": "English: Objection!"})

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    out = _post_generate("http://x", "m", "prompt", 64, 5.0, "English")
    assert out == "Objection!"


def test_post_generate_strips_prompt_echo(monkeypatch):
    import urllib.request as U

    def fake_urlopen(req, timeout=None):
        return _Resp({"response": "prompt-RESPONSE"})

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    assert _post_generate("http://x", "m", "prompt", 64, 5.0) == "-RESPONSE"


def test_post_generate_requires_a_model():
    with pytest.raises(TranslateError, match="no ollama model selected"):
        _post_generate("http://x", "", "prompt", 64, 5.0)


# -- TranslateGemma official prompt ------------------------------------------

def test_translategemma_prompt_format():
    p = build_translategemma_prompt("異議あり!", "Japanese", "English")
    assert p.startswith(
        "You are a professional Japanese (ja) to English (en) translator. ")
    assert "Produce only the English translation, without any additional " \
           "explanations or commentary." in p
    # the two blank lines before the text are part of the official spec
    assert p.endswith("Please translate the following Japanese text "
                       "into English:\n\n\n異議あり!")
    assert "\n\n\n\n" not in p


def test_translategemma_prompt_codes():
    p = build_translategemma_prompt("你好", "Chinese (Simplified)", "Korean")
    assert "Chinese (Simplified) (zh-Hans) to Korean (ko) translator" in p
    assert "Please translate the following Chinese (Simplified) text " \
           "into Korean:" in p
    p2 = build_translategemma_prompt("文本", "Chinese (Traditional)", "English")
    assert "Chinese (Traditional) (zh-Hant) to English (en) translator" in p2


def test_translategemma_prompt_rejects_unknown_language():
    with pytest.raises(TranslateError, match="no TranslateGemma code"):
        build_translategemma_prompt("привет", "Russian", "English")


def test_is_translategemma():
    assert is_translategemma("translategemma")
    assert is_translategemma("translategemma:4b")
    assert is_translategemma("hf.co/google/translategemma-12b-it")
    assert not is_translategemma("qwen2.5:7b")
    assert not is_translategemma("")
    assert not is_translategemma(None)


def test_translategemma_translate_official_template_on_the_wire(monkeypatch):
    import urllib.request as U

    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["body"] = json.loads(req.data.decode())
        return _Resp({"response": "Objection!"})

    monkeypatch.setattr(U, "urlopen", fake_urlopen)
    t = OllamaTranslateGemmaTranslator(model="translategemma:4b")
    res = t.translate("異議あり!", "Japanese", "English",
                      context=["前の行"])   # no context slot: must be ignored
    assert res.text == "Objection!"
    assert res.provider == "ollama-translategemma:translategemma:4b"
    assert captured["body"]["model"] == "translategemma:4b"
    assert captured["body"]["prompt"].startswith(
        "You are a professional Japanese (ja) to English (en) translator. ")
    assert captured["body"]["prompt"].endswith(
        "into English:\n\n\n異議あり!")
    assert "Previous lines" not in captured["body"]["prompt"]
    assert captured["body"]["options"]["temperature"] == 0


def test_translategemma_empty_response_raises(monkeypatch):
    import urllib.request as U

    monkeypatch.setattr(U, "urlopen",
                        lambda req, timeout=None: _Resp({"response": "  "}))
    t = OllamaTranslateGemmaTranslator()
    with pytest.raises(TranslateError, match="empty response"):
        t.translate("こんにちは", "Japanese", "English")


# -- chain dispatch -----------------------------------------------------------

def test_chain_ollama_dispatches_by_model():
    chain = TranslatorChain.from_names(["ollama"], ollama_model="translategemma:4b",
                                       use_cache=False)
    assert isinstance(chain.translators[0], OllamaTranslateGemmaTranslator)
    chain = TranslatorChain.from_names(["ollama"], ollama_model="qwen2.5:7b",
                                       use_cache=False)
    assert isinstance(chain.translators[0], OllamaGenericTranslator)


def test_chain_explicit_translategemma_ids():
    chain = TranslatorChain.from_names(["ollama:translategemma:12b"], use_cache=False)
    t = chain.translators[0]
    assert isinstance(t, OllamaTranslateGemmaTranslator)
    assert t.model == "translategemma:12b"
    # explicit id forces a translategemma model even when ollama_model is not one
    chain = TranslatorChain.from_names(["ollama-translategemma"],
                                       ollama_model="qwen2.5:7b", use_cache=False)
    t = chain.translators[0]
    assert isinstance(t, OllamaTranslateGemmaTranslator)
    assert t.model == "translategemma:4b"
