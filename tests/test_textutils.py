from crescent.textutils import clean_ocr_text, guess_source_lang, join_ocr_lines, strip_furigana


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
