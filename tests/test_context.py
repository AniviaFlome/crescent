from crescent.translate.base import TranslateResult, Translator
from crescent.translate.chain import TranslatorChain
from crescent.translate.ollama import build_milmmt_prompt


class Recorder(Translator):
    name = "rec"

    def __init__(self):
        self.seen = None

    def translate(self, text, src="Japanese", dst="English", context=None):
        self.seen = context
        return TranslateResult("ok", self.name)


def test_chain_forwards_context():
    r = Recorder()
    TranslatorChain([r]).translate("a", "Japanese", "English", ["prev1", "prev2"])
    assert r.seen == ["prev1", "prev2"]


def test_chain_context_defaults_none():
    r = Recorder()
    TranslatorChain([r]).translate("a")
    assert r.seen is None


def test_milmmt_prompt_without_context():
    p = build_milmmt_prompt("x", "Japanese", "English")
    assert "Previous lines" not in p
    assert p == "Translate this from Japanese to English:\nJapanese: x\nEnglish:"


def test_milmmt_prompt_with_context():
    p = build_milmmt_prompt("x", "Japanese", "English", ["line1", "line2"])
    assert "Previous lines:" in p
    assert "line1" in p and "line2" in p
    assert p.endswith("Japanese: x\nEnglish:")


def test_milmmt_prompt_caps_context():
    p = build_milmmt_prompt("x", "Japanese", "English", [f"l{i}" for i in range(20)])
    assert "l19" in p and "l0" not in p
