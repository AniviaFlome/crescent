from crescent.textio.filetrans import iter_file_texts
from crescent.textprocess import (
    TextProcessor,
    _dedup_progressive,
    _dedup_repeat_chars,
    _dedup_repeat_lines,
    strip_braces,
    strip_html,
)
from crescent.translate.base import TranslateResult, Translator
from crescent.translate.cache import TranslationCache
from crescent.translate.chain import TranslatorChain


class Ok(Translator):
    name = "ok"

    def translate(self, text, src="Japanese", dst="English", context=None):
        return TranslateResult(text.upper(), self.name)


class Fail(Translator):
    name = "fail"

    def translate(self, text, src="Japanese", dst="English", context=None):
        from crescent.translate.base import TranslateError
        raise TranslateError("nope")


def test_cache_memory_roundtrip(tmp_path):
    c = TranslationCache(None)
    assert c.get("google", "Japanese", "English", "hello") is None
    c.put("google", "Japanese", "English", "hello", "HELLO")
    assert c.get("google", "Japanese", "English", "hello") == "HELLO"
    c.close()


def test_cache_sqlite_roundtrip(tmp_path):
    c = TranslationCache(tmp_path)
    c.put("bing", "Japanese", "English", "test", "TEST")
    c2 = TranslationCache(tmp_path)
    # New instance reads from disk (memory empty).
    assert c2.get("bing", "Japanese", "English", "test") == "TEST"
    c.close()
    c2.close()


def test_chain_translate_all_concurrent():
    c = TranslatorChain([Ok(), Fail()], use_cache=False)
    r = c.translate_all("hello")
    assert r.result is not None and r.result.text == "HELLO"
    assert len(r.all_results) == 1
    assert any(not a.ok for a in r.attempts)


def test_chain_cache_hit_avoids_network():
    calls = []

    class Counting(Translator):
        name = "count"

        def translate(self, text, src="Japanese", dst="English", context=None):
            calls.append(text)
            return TranslateResult("OUT", self.name)

    cache = TranslationCache(None)
    c = TranslatorChain([Counting()], cache=cache, use_cache=True)
    c.translate("hello")
    c.translate("hello")
    assert len(calls) == 1


def test_chain_src_same_as_dst():
    c = TranslatorChain([Ok()], use_cache=False)
    r = c.translate("hello", "English", "English")
    assert r.result is not None and r.result.provider == "passthrough"


def test_from_names_new_engines():
    c = TranslatorChain.from_names(
        ["bing", "mymemory", "lingva", "libre"], use_cache=False)
    names = [t.name for t in c.translators]
    assert names == ["bing", "mymemory", "lingva", "libre"]


def test_textprocess_dedup():
    assert _dedup_repeat_chars("AAABBB") == "AB"
    assert _dedup_repeat_lines("ABCDABCD") == "ABCD"
    assert _dedup_progressive("ABCD BCD CD D") == "ABCD"
    assert strip_html("<b>hi</b>") == "hi"
    assert strip_braces("{漢字/かんじ}") == "漢字"


def test_textprocessor_pipeline():
    tp = TextProcessor()
    assert tp.process("<b>hello</b>\nworld") == "hello world"


def test_textprocessor_embed_mode_keeps_markup():
    # Embed mode mirrors Luna's restriction: in-game markup must survive
    # so the engine can render it (stripping is for plain reads only).
    tp = TextProcessor(embed_mode=True)
    assert tp.process("<b>hello</b>") == "<b>hello</b>"
    # Non-embed mode keeps stripping tags.
    assert TextProcessor().process("<b>hello</b>") == "hello"


def test_filetrans_txt_and_srt(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("line1\n\nline2\n", encoding="utf-8")
    pairs = iter_file_texts(p)
    assert [t for _, t in pairs] == ["line1", "line2"]
    s = tmp_path / "b.srt"
    s.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n\n", encoding="utf-8")
    assert iter_file_texts(s) == [("0", "Hello")]


def test_filetrans_json(tmp_path):
    p = tmp_path / "a.json"
    import json
    p.write_text(json.dumps({"k": "hello"}), encoding="utf-8")
    assert iter_file_texts(p) == [("k", "hello")]
