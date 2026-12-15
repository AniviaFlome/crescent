from crescent.textutils import (
    clean_ocr_text,
    guess_source_lang,
    join_ocr_lines,
    strip_furigana,
    text_similarity,
)


def test_strip_furigana():
    assert strip_furigana("漢字(かんじ)テスト") == "漢字テスト"


def test_join_cjk_no_space():
    assert join_ocr_lines(["異議", "あり"]) == "異議あり"


def test_join_latin_space():
    assert join_ocr_lines(["Objection", "sustained"]) == "Objection sustained"


def test_clean_list():
    assert clean_ocr_text(["異議", "あり!"]) == "異議あり!"


def test_guess_lang():
    assert guess_source_lang("異議あり!") == "Japanese"
    assert guess_source_lang("hello world") == "English"


def test_similarity_identical():
    assert text_similarity("異議あり!", "異議あり!") == 1.0


def test_similarity_jitter_high():
    assert text_similarity("今日はいい天気ですね!", "今日はいい天気ですね。") > 0.9


def test_similarity_different_low():
    assert text_similarity("異議あり!", "完全に別の文章ですよ") < 0.5


def test_similarity_empty():
    assert text_similarity("", "abc") == 0.0
    assert text_similarity("", "") == 1.0


def test_guess_lang_turkish():
    # Dotless i / s-cedilla are the distinguishing letters.
    assert guess_source_lang("Kılıcı al ve kapıyı aç") == "Turkish"
    assert guess_source_lang("Şimdi oyunu başlat") == "Turkish"


def test_guess_latin_ties_do_not_bias_english():
    # "a" scores for English, Czech, Portuguese...; equal scores must be
    # reported as uncertain rather than defaulting to English.
    assert guess_source_lang("a a") == ""
    assert guess_source_lang("is is") == ""


def test_levenshtein_distance_luna_gate_cases():
    from crescent.textutils import levenshtein_distance as d
    assert d("", "") == 0
    assert d("abc", "") == 3
    assert d("", "abc") == 3
    assert d("今日はいい天気ですね!", "今日はいい天気ですね。") == 1
    assert d("kitten", "sitting") == 3
    assert d("完全に別の文章", "異議あり") > 3
    # Bounded path never explodes on absurd input.
    assert d("x" * 5000, "y" * 5000) == 5000
