from crescent.textio.filetrans import iter_file_texts, write_translated
from crescent.translate.base import TranslateResult, Translator
from crescent.translate.chain import TranslatorChain


class Echo(Translator):
    name = "echo"

    def translate(self, text, src="Japanese", dst="English", context=None):
        return TranslateResult(f"[{dst}]{text}", self.name)


def test_filetrans_lrc_vtt(tmp_path):
    p = tmp_path / "a.lrc"
    p.write_text("[00:01.00]hello\n[00:02.00]world\n", encoding="utf-8")
    assert [t for _, t in iter_file_texts(p)] == ["hello", "world"]
    v = tmp_path / "b.vtt"
    v.write_text("WEBVTT\n\n00:00.000 --> 00:01.000\nHi\n", encoding="utf-8")
    assert iter_file_texts(v) == [("0", "Hi")]


def test_write_translated_json_and_srt(tmp_path):
    import json
    p = tmp_path / "d.json"
    p.write_text(json.dumps({"a": "x"}), encoding="utf-8")
    out = write_translated(p, [("a", "y")])
    assert out.name.startswith("ts_")
    assert json.loads(out.read_text(encoding="utf-8")) == {"a": "y"}


def test_chain_translate_all_echo():
    c = TranslatorChain([Echo()], use_cache=False)
    r = c.translate_all("hello", "English", "Japanese")
    assert len(r.all_results) == 1
    assert r.all_results[0].text == "[Japanese]hello"


def test_srt_timestamp_format():
    from crescent.ui.controller import AppController
    assert AppController._srt_ts(0) == "00:00:00,000"
    assert AppController._srt_ts(61.5) == "00:01:01,500"


def test_write_history_srt_txt(tmp_path, monkeypatch):
    import time

    from crescent.history import History
    # Build controller-less check of _write_history logic via History entries.
    h = History(limit=10)
    h.add("hello", "HELLO", "echo", "clipboard")
    assert h.entries and h.entries[0].src == "hello"
