"""Offline JMdict/EDICT manager, parsers and index tests."""
from __future__ import annotations

import gzip
import json
from concurrent.futures import ThreadPoolExecutor

from crescent.dict import jmdict


def _xml_payload() -> bytes:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<JMdict>
  <entry>
    <ent_seq>1</ent_seq>
    <k_ele><keb>日本</keb></k_ele>
    <r_ele><reb>にほん</reb></r_ele>
    <sense><pos>noun</pos><gloss>Japan</gloss>
      <gloss>the Japanese islands</gloss></sense>
  </entry>
  <entry>
    <ent_seq>2</ent_seq>
    <k_ele><keb>食べる</keb></k_ele>
    <r_ele><reb>たべる</reb></r_ele>
    <sense><pos>verb</pos><gloss>to eat</gloss></sense>
  </entry>
</JMdict>
"""
    return gzip.compress(xml.encode("utf-8"))


class _FakeResp:
    def __init__(self, payload: bytes):
        self._payload = payload
        self._pos = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            chunk = self._payload[self._pos:]
            self._pos = len(self._payload)
            return chunk
        chunk = self._payload[self._pos:self._pos + n]
        self._pos += len(chunk)
        return chunk


def _patch_urlopen(monkeypatch, payloads):
    if isinstance(payloads, (bytes, bytearray)):
        payloads = [bytes(payloads)]
    elif isinstance(payloads, BaseException):
        payloads = [payloads]
    calls = []
    queue = list(payloads)

    def fake_urlopen(req, timeout=90.0):
        calls.append((req.full_url, timeout))
        if not queue:
            raise OSError("no queued response")
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, BaseException):
            raise item
        return _FakeResp(item)

    monkeypatch.setattr(jmdict.urllib.request, "urlopen", fake_urlopen)
    return calls


def test_parse_edict2_unicode_reading_and_pos():
    text = (
        "\ufeff# comment\r\n"
        "日本 [にほん(P);にっぽん] /(n) Japan/the Japanese islands/\r\n"
        "食べる [たべる] /(v1,vt) to eat/to consume/\r\n"
        "broken line without slashes\n"
        " only //\n"
    )
    rows = jmdict.parse_edict(text)
    assert len(rows) == 2
    assert rows[0] == {
        "word": "日本",
        "reading": "にほん",
        "meanings": ["Japan", "the Japanese islands"],
        "parts": ["n"],
        "source": "jmdict",
    }
    assert rows[1]["word"] == "食べる"
    assert rows[1]["reading"] == "たべる"
    assert rows[1]["parts"] == ["v1", "vt"]
    assert jmdict.parse_edict2(text) == rows
    # Meaning/parts caps follow the legacy Jisho row contract.
    many = jmdict.parse_edict(
        "語 [ご] /(n,adj,adv) one/two/three/four/five/\n")
    assert len(many[0]["meanings"]) == 3
    assert len(many[0]["parts"]) == 2


def test_parse_jmdict_xml_unicode_and_malformed_tolerance():
    xml = _xml_payload()
    rows = jmdict.parse_dictionary_bytes(xml)
    assert len(rows) == 2
    assert rows[0]["word"] == "日本"
    assert rows[0]["reading"] == "にほん"
    assert rows[0]["meanings"][:2] == ["Japan", "the Japanese islands"]
    assert rows[1]["parts"] == ["verb"]

    truncated = (
        "<JMdict><entry><k_ele><keb>日本</keb></k_ele>"
        "<r_ele><reb>にほん</reb></r_ele>"
        "<sense><gloss>Japan</gloss></sense></entry>"
        "<entry><k_ele><keb>壊"
    )
    partial = jmdict.parse_jmdict_xml(truncated)
    assert partial and partial[0]["word"] == "日本"

    entity_doc = (
        "<JMdict><entry><k_ele><keb>猫</keb></k_ele>"
        "<r_ele><reb>ねこ</reb></r_ele>"
        "<sense><pos>&n;</pos><gloss>cat &amp; pet</gloss></sense></entry></JMdict>"
    )
    entity_rows = jmdict.parse_jmdict_xml(entity_doc)
    assert entity_rows and entity_rows[0]["word"] == "猫"
    assert entity_rows[0]["meanings"] == ["cat & pet"]

    # External entities are never resolved/fetched.
    xxe = (
        '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        "<JMdict><entry><k_ele><keb>&xxe;</keb></k_ele>"
        "<r_ele><reb>x</reb></r_ele><sense><gloss>x</gloss></sense></entry></JMdict>"
    )
    assert jmdict.parse_jmdict_xml(xxe) == []
    assert jmdict.parse_jmdict_xml(b"<not xml") == []


def test_parse_jmdict_json_and_malformed():
    payload = json.dumps({
        "words": [
            {
                "id": "1",
                "kanji": [{"text": "日本"}],
                "kana": [{"text": "にほん"}],
                "sense": [{
                    "partOfSpeech": ["n"],
                    "gloss": [{"text": "Japan"}, {"text": "the islands"}],
                }],
            },
            {"kanji": [{"text": "猫"}], "kana": [{"text": "ねこ"}],
             "sense": [{"partOfSpeech": "n", "gloss": "cat"}]},
        ]
    }, ensure_ascii=False)
    rows = jmdict.parse_dictionary_bytes(payload.encode("utf-8"))
    assert len(rows) == 2
    assert rows[0]["word"] == "日本" and rows[0]["reading"] == "にほん"
    assert rows[0]["parts"] == ["n"]
    assert rows[1]["word"] == "猫" and rows[1]["meanings"] == ["cat"]
    assert jmdict.parse_jmdict_json("{not json") == []
    assert jmdict.parse_jmdict_json('{"words": "nope"}') == []
    assert jmdict.parse_dictionary_bytes(b"\x1f\x8b\x00broken gzip") == []


def test_index_exact_prefix_reading_and_bounded_search():
    entries = [
        {"word": "日本", "reading": "にほん", "meanings": ["Japan"], "parts": ["n"]},
        {"word": "日本語", "reading": "にほんご",
         "meanings": ["Japanese language"], "parts": ["n"]},
        {"word": "日本人", "reading": "にほんじん",
         "meanings": ["Japanese person"], "parts": ["n"]},
        {"word": "食べる", "reading": "たべる", "meanings": ["to eat"], "parts": ["v1"]},
    ]
    index = jmdict.JmdictIndex(entries)
    exact = index.search("日本", mode="exact")
    assert [r["word"] for r in exact] == ["日本"]
    assert [r["word"] for r in index.search("にほん", mode="reading")] == ["日本"]
    assert index.search("食べる", mode="exact")[0]["word"] == "食べる"
    prefix = index.search("日本", mode="prefix", limit=2)
    assert len(prefix) == 2
    assert prefix[0]["word"] in ("日本", "日本語", "日本人")
    auto = index.search("日本", mode="auto", limit=1)
    assert auto[0]["word"] == "日本"
    reading_prefix = index.search("にほん", mode="prefix", limit=10)
    assert {r["word"] for r in reading_prefix} == {"日本", "日本語", "日本人"}
    assert index.search("", mode="auto") == []
    assert len(index.search("日本", mode="prefix", limit=100)) == 3
    # Results are copies and cannot mutate the index.
    exact[0]["meanings"].append("MUTATED")
    assert "MUTATED" not in index.search("日本")[0]["meanings"]

    # Concurrent reads are safe while the index builds lazily.
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda _i: index.search("日本", mode="auto")[0]["word"], range(40)))
    assert all(word == "日本" for word in results)


def test_download_cache_atomic_0600_validation_and_refresh(tmp_path, monkeypatch):
    payload = _xml_payload()
    calls = _patch_urlopen(monkeypatch, payload)
    manager = jmdict.JmdictManager(data_dir_path=tmp_path)
    result = manager.ensure(url="https://example.test/JMdict.gz")
    assert result["ok"] is True
    assert result["entries"] == 2
    assert result["cached"] is False
    assert len(calls) == 1
    raw = manager.raw_path()
    assert raw.is_file() and raw.read_bytes() == payload
    assert raw.stat().st_mode & 0o777 == 0o600
    assert manager.index_path().stat().st_mode & 0o777 == 0o600
    assert manager.meta_path().stat().st_mode & 0o777 == 0o600
    assert not list(tmp_path.glob("*.part"))
    assert not list(tmp_path.glob("*.download"))
    status = manager.status()
    assert status["available"] is True and status["entries"] == 2
    assert status["bytes"] == len(payload)

    # Cached ensure does not hit the network again.
    cached = manager.ensure(url="https://example.test/JMdict.gz")
    assert cached["ok"] is True and cached["cached"] is True
    assert len(calls) == 1
    assert manager.lookup("日本")[0]["word"] == "日本"

    # Refresh replaces with a new valid payload.
    new_xml = (
        "<JMdict><entry><k_ele><keb>猫</keb></k_ele>"
        "<r_ele><reb>ねこ</reb></r_ele>"
        "<sense><gloss>cat</gloss></sense></entry></JMdict>"
    )
    calls = _patch_urlopen(monkeypatch, gzip.compress(new_xml.encode()))
    refreshed = manager.refresh(url="https://example.test/JMdict.gz")
    assert refreshed["ok"] is True and refreshed["entries"] == 1
    assert manager.lookup("猫")[0]["word"] == "猫"
    assert manager.lookup("日本") == []

    # A failed refresh keeps the previous valid dictionary intact.
    _patch_urlopen(monkeypatch, b"not a dictionary")
    failed = manager.refresh(url="https://example.test/JMdict.gz")
    assert failed["ok"] is False
    assert "validation" in failed["error"].lower() or "small" in failed["error"].lower()
    assert manager.lookup("猫")[0]["word"] == "猫"
    assert manager.raw_path().is_file()
    assert not list(tmp_path.glob("*.part"))
    assert not list(tmp_path.glob("*.download"))


def test_download_checksum_size_limit_and_errors_fail_soft(tmp_path, monkeypatch):
    payload = _xml_payload()
    _patch_urlopen(monkeypatch, payload)
    manager = jmdict.JmdictManager(data_dir_path=tmp_path / "checksum")
    bad = manager.ensure(url="https://example.test/x", expected_sha256="deadbeef")
    assert bad["ok"] is False and "checksum" in bad["error"].lower()
    assert not manager.raw_path().exists()

    tiny = manager.ensure(url="https://example.test/x", max_bytes=16)
    assert tiny["ok"] is False and "size limit" in tiny["error"].lower()
    assert not manager.raw_path().exists()

    _patch_urlopen(monkeypatch, OSError("offline"))
    offline = manager.download(url="https://example.test/x")
    assert offline["ok"] is False
    assert "download failed" in offline["error"].lower()
    assert not manager.raw_path().exists()

    # Truncated/invalid payload validation failure is fail-soft too.
    _patch_urlopen(monkeypatch, b"just some text that is not edict")
    invalid = manager.download(url="https://example.test/x")
    assert invalid["ok"] is False
    assert not manager.raw_path().exists()
    assert not list((tmp_path / "checksum").glob("*.part"))


def test_local_dictionary_file_and_xdg_paths(tmp_path, monkeypatch):
    local = tmp_path / "custom.edict"
    local.write_text(
        "日本 [にほん] /(n) Japan/\n猫 [ねこ] /(n) cat/\n", encoding="utf-8")
    manager = jmdict.JmdictManager(local_file=local)
    status = manager.status()
    assert status["available"] is True and status["source"] == "local"
    assert manager.ensure()["ok"] is True
    assert manager.lookup("日本")[0]["meanings"] == ["Japan"]
    assert manager.search("ねこ", mode="reading")[0]["word"] == "猫"
    assert local.read_text(encoding="utf-8").startswith("日本")

    missing = jmdict.JmdictManager(local_file=tmp_path / "missing.edict")
    assert missing.status()["available"] is False
    assert missing.ensure()["ok"] is False
    assert missing.lookup("日本") == []

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg-cache"))
    monkeypatch.delenv("CRESCENT_DICT_DIR", raising=False)
    monkeypatch.delenv("CRESCENT_DICT_CACHE_DIR", raising=False)
    assert jmdict.data_dir() == tmp_path / "xdg-data" / "crescent" / "dict"
    assert jmdict.cache_dir() == tmp_path / "xdg-cache" / "crescent" / "dict"


def test_legacy_xml_fixture_entity_dtd_tolerated():
    # A JMdict-like document with an internal entity declaration must parse
    # without fetching anything; ElementTree may reject it, so the tolerant
    # fallback should still find the entry.
    doc = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE JMdict [
<!ENTITY n "noun">
]>
<JMdict>
  <entry>
    <k_ele><keb>水</keb></k_ele>
    <r_ele><reb>みず</reb></r_ele>
    <sense><pos>&n;</pos><gloss>water</gloss></sense>
  </entry>
</JMdict>
"""
    rows = jmdict.parse_jmdict_xml(doc)
    assert rows and rows[0]["word"] == "水"
    assert rows[0]["meanings"] == ["water"]
    assert "water" in rows[0]["meanings"]
