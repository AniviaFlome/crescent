from crescent.translate.base import TranslateResult, Translator
from crescent.translate.chain import TranslatorChain
from crescent.translate.ollama import build_milmmt_prompt


class Ok(Translator):
    name = "ok"

    def translate(self, text, src="Japanese", dst="English", context=None):
        return TranslateResult(text.upper(), self.name)


class Fail(Translator):
    name = "fail"

    def translate(self, text, src="Japanese", dst="English", context=None):
        from crescent.translate.base import TranslateError
        raise TranslateError("nope")


def test_chain_fallback():
    c = TranslatorChain([Fail(), Ok()])
    r = c.translate("異議あり")
    assert r.result is not None and r.result.text == "異議あり".upper()
    assert r.errors and "fail" in r.errors[0]


def test_chain_empty():
    c = TranslatorChain([Ok()])
    r = c.translate("   ")
    assert r.result is not None and r.result.text == ""


def test_milmmt_prompt_format():
    p = build_milmmt_prompt("異議あり!", "Japanese", "English")
    assert p == "Translate this from Japanese to English:\nJapanese: 異議あり!\nEnglish:"


def test_from_names_defaults_google():
    c = TranslatorChain.from_names([])
    assert c.translators and c.translators[0].name == "google"


def test_from_names_milmmt():
    c = TranslatorChain.from_names(["ollama-milmmt"], ollama_host="http://127.0.0.1:11434")
    assert c.translators[0].name == "ollama-milmmt"


def test_from_names_ollama_uses_configured_model():
    c = TranslatorChain.from_names(["ollama"], ollama_model="qwen2.5:7b")
    assert len(c.translators) == 1
    assert c.translators[0].name == "ollama-generic"
    assert c.translators[0].model == "qwen2.5:7b"


def test_migrate_providers_collapses_ollama():
    from crescent.config import _migrate_providers
    assert _migrate_providers(["google", "ollama-milmmt", "ollama:qwen", "deepl"]) == [
        "google", "ollama", "deepl"]
    assert _migrate_providers([]) == ["google"]
