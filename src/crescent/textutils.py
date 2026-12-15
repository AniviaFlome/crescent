"""Shared text utilities: cleaning, stability, language helpers. Stdlib only."""
from __future__ import annotations

import hashlib
import re
import unicodedata

# Furigana in parentheses often survives OCR: 漢字(かんじ) -> 漢字
_FURIGANA_PAREN = re.compile(r"([\u4e00-\u9fff\u3400-\u4dbf]+)\(([\u3040-\u309f]+)\)")
_REPEAT_LINE = re.compile(r"(.+?)\1{2,}")
_WHITESPACE = re.compile(r"[ \t\u3000]+")
_CJK_PUNCT_FIX = str.maketrans({"．": ".", "，": ",", "：": ":", "！": "!", "？": "?"})


def image_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_stable(h1: str | None, h2: str | None) -> bool:
    return h1 is not None and h1 == h2


def strip_furigana(text: str) -> str:
    """Remove parenthesised kana readings after kanji, keep kanji."""
    return _FURIGANA_PAREN.sub(r"\1", text)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(_CJK_PUNCT_FIX)
    text = _WHITESPACE.sub(" ", text)
    return text.strip()


def join_ocr_lines(lines: list[str]) -> str:
    """Join OCR lines: no space for CJK, space for latin."""
    out: list[str] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if out and _is_cjk(line[0]) and _is_cjk(out[-1][-1:] if out[-1] else ""):
            out.append(line)
        elif out:
            out.append(" " + line)
        else:
            out.append(line)
    return "".join(out).strip()


def _is_cjk(ch: str) -> bool:
    if not ch:
        return False
    o = ord(ch)
    return (
        0x3040 <= o <= 0x30FF  # hiragana/katakana
        or 0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0xFF00 <= o <= 0xFFEF
    )


def clean_ocr_text(raw: str | list[str]) -> str:
    if isinstance(raw, list):
        text = join_ocr_lines(raw)
    else:
        text = raw.replace("\n", " ")
    text = strip_furigana(text)
    text = normalize(text)
    # collapse accidental 5x+ non-digit char stutter from typewriter polling
    text = re.sub(r"([^\d])\1{4,}", r"\1\1", text)
    return text


def text_similarity(a: str, b: str) -> float:
    """Similarity ratio in [0, 1].

    1.0 for identical text after normalization, 0.0 when either side is
    empty. difflib is plenty fast for textbox-length strings.
    """
    a = normalize(a or "")
    b = normalize(b or "")
    if not a or not b:
        return 1.0 if a == b else 0.0
    if a == b:
        return 1.0
    # Lengths far apart can never reach a high threshold; skip the O(n*m).
    longest = max(len(a), len(b))
    if abs(len(a) - len(b)) > longest // 2:
        return 0.0
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a, b).ratio()


def looks_japanese(text: str) -> bool:
    """True when text contains Japanese kana (hiragana/katakana)."""
    return any(0x3040 <= ord(c) <= 0x30FF for c in text)


_TURKISH = re.compile(r"[ıİşŞğĞ]")
_CYRILLIC = re.compile(r"[\u0400-\u04ff]")
_UKRAINIAN = re.compile(r"[іїєґІЇЄҐ]")
_BULGARIAN_WORDS = ("здравей", "благодаря", "как си", "добър ден", "моля", "свят")
_GREEK = re.compile(r"[\u0370-\u03ff]")
_ARABIC = re.compile(r"[\u0600-\u06ff]")
_HEBREW = re.compile(r"[\u0590-\u05ff]")
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_THAI = re.compile(r"[\u0e00-\u0e7f]")

# Common function words for Latin-script languages.  Scores are intentionally
# conservative: ambiguous short strings return "" so callers can fall back to
# the configured source language or let providers auto-detect instead of
# mislabeling French/Spanish/German as English.
_LATIN_HINTS: dict[str, set[str]] = {
    "English": {"the", "is", "are", "was", "were", "you", "i", "it", "this", "that", "and", "to", "of", "in", "for", "not", "with", "have", "has", "do", "does", "what", "hello", "world", "love", "please", "thank", "there", "here", "my", "your", "we", "they", "he", "she", "on", "at", "be", "can", "will", "would", "should", "hold", "dont", "im", "its", "a", "an"},
    "French": {"le", "la", "les", "des", "est", "et", "un", "une", "vous", "tu", "je", "il", "elle", "nous", "bonjour", "merci", "comment", "allez", "suis", "pas", "que", "qui", "dans", "pour", "avec", "sur", "ce", "cette", "sont", "très", "oui", "non", "monde", "salut", "bonsoir", "au", "revoir", "plaît", "beaucoup"},
    "German": {"der", "die", "das", "und", "ist", "nicht", "ich", "du", "er", "sie", "es", "wir", "ihr", "ein", "eine", "einen", "dem", "den", "mit", "für", "auf", "von", "zu", "guten", "morgen", "danke", "wie", "geht", "dir", "bitte", "hallo", "welt", "sind", "haben", "sein", "werden", "auch", "oder", "aber", "gut", "tag"},
    "Spanish": {"el", "la", "los", "las", "de", "del", "que", "y", "en", "un", "una", "es", "son", "por", "para", "con", "no", "se", "lo", "como", "más", "pero", "está", "están", "hola", "gracias", "dónde", "donde", "cuál", "cómo", "muy", "bien", "buenos", "días", "mundo", "tengo", "quiero", "eres", "soy", "estás", "estas", "buenas", "noches"},
    "Portuguese": {"o", "a", "os", "as", "de", "do", "da", "que", "e", "em", "um", "uma", "é", "são", "para", "com", "não", "se", "por", "mais", "mas", "como", "está", "olá", "obrigado", "obrigada", "você", "voce", "bom", "dia", "tudo", "bem", "mundo", "eu", "meu", "minha", "muito", "estou", "estás"},
    "Italian": {"il", "lo", "la", "i", "gli", "le", "di", "del", "della", "che", "e", "è", "un", "una", "per", "con", "non", "sono", "come", "ciao", "grazie", "buongiorno", "stai", "bene", "mondo", "questo", "questa", "molto", "anche", "ma", "dove", "buonasera"},
    "Dutch": {"de", "het", "een", "en", "is", "zijn", "ik", "je", "jij", "hij", "zij", "wij", "niet", "van", "voor", "met", "op", "te", "dat", "dit", "hoe", "gaat", "hallo", "goedemorgen", "dank", "bedankt", "wereld", "als", "maar", "ook", "goed"},
    "Polish": {"i", "w", "na", "nie", "jest", "to", "że", "się", "z", "do", "jak", "co", "dzień", "dobry", "dziękuję", "proszę", "jestem", "masz", "bardzo", "świat", "tak", "cześć"},
    "Czech": {"a", "v", "na", "je", "to", "že", "se", "z", "do", "jak", "co", "dobrý", "den", "děkuji", "prosím", "jsem", "máš", "velmi", "svět", "ano", "ne", "ahoj"},
    "Swedish": {"och", "är", "det", "att", "i", "en", "ett", "jag", "du", "han", "hon", "vi", "inte", "på", "med", "för", "av", "som", "hej", "god", "morgon", "tack", "hur", "mår", "världen", "mycket"},
    "Danish": {"og", "er", "det", "at", "i", "en", "et", "jeg", "du", "han", "hun", "vi", "ikke", "på", "med", "for", "af", "som", "hej", "godmorgen", "tak", "hvordan", "går", "verden", "meget"},
    "Norwegian": {"og", "er", "det", "at", "i", "en", "et", "jeg", "du", "han", "hun", "vi", "ikke", "på", "med", "for", "av", "som", "hei", "god", "morgen", "takk", "hvordan", "går", "verden", "veldig"},
    "Finnish": {"ja", "on", "ei", "se", "että", "minä", "sinä", "hän", "me", "te", "he", "yksi", "kanssa", "varten", "mutta", "niin", "kuin", "hyvää", "huomenta", "kiitos", "mitä", "kuuluu", "maailma", "olen", "olet"},
    "Turkish": {"ve", "bir", "bu", "şu", "için", "ile", "değil", "ne", "nasıl", "merhaba", "teşekkür", "evet", "hayır", "ben", "sen", "o", "biz", "siz", "onlar", "var", "yok", "çok", "iyi", "günaydın", "dünya"},
    "Romanian": {"și", "este", "sunt", "un", "o", "de", "la", "în", "cu", "nu", "pe", "pentru", "că", "ce", "cum", "bună", "mulțumesc", "ziua", "lume", "foarte", "bine", "da", "eu", "tu"},
    "Hungarian": {"és", "van", "nem", "egy", "az", "a", "hogy", "én", "te", "ő", "mi", "ti", "ők", "ez", "meg", "de", "mint", "jó", "reggelt", "köszönöm", "vagy", "világ", "nagyon", "igen"},
    "Indonesian": {"dan", "yang", "di", "ke", "dari", "ini", "itu", "tidak", "ada", "saya", "kamu", "anda", "dia", "kami", "kita", "untuk", "dengan", "apa", "bagaimana", "selamat", "pagi", "terima", "kasih", "dunia", "sangat", "baik", "ya"},
    "Vietnamese": {"xin", "chào", "bạn", "khỏe", "không", "là", "của", "và", "có", "một", "những", "được", "tôi", "anh", "em", "này", "đó", "rất", "cảm", "ơn"},
}

# Low-false-positive diacritics used as an extra signal (2 points each).
_STRONG_MARKS: dict[str, str] = {
    "Turkish": "ıİşŞğĞ",
    "Vietnamese": "ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ",
    "Polish": "ąćęłńśźż",
    "Czech": "řěů",
    "Romanian": "ăâîșț",
    "Hungarian": "őű",
    "German": "ß",
    "Spanish": "ñ¿¡",
    "Portuguese": "ãõ",
    "French": "œ",
}
_LATIN_ORDER = list(_LATIN_HINTS)
_TOKEN_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def _guess_latin(text: str) -> str:
    tokens = [t.lower() for t in _TOKEN_RE.findall(text or "")]
    if not tokens:
        return ""
    chars = set(text or "")
    scores: dict[str, float] = {}
    for lang, hints in _LATIN_HINTS.items():
        score = float(sum(1 for tok in tokens if tok in hints))
        marks = set(_STRONG_MARKS.get(lang, "")) & chars
        score += 2.0 * len(marks)
        scores[lang] = score
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], _LATIN_ORDER.index(kv[0])))
    best_lang, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    if best_score < 2.0:
        return ""
    if second_score == best_score:
        # Ambiguous between two Latin languages (including a tie with
        # English): let the caller/provider decide instead of biasing English.
        return ""
    return best_lang


def guess_source_lang(text: str, *, default_cjk: str = "Chinese (Simplified)") -> str:
    """Best-effort script/language guess; returns "" when genuinely uncertain.

    Non-Latin scripts are detected deterministically; Latin-script languages
    use function words plus distinctive diacritics and never default to
    English on weak evidence.
    """
    t = text or ""
    if looks_japanese(t):
        return "Japanese"
    if re.search(r"[\uac00-\ud7af]", t):
        return "Korean"
    if re.search(r"[\u4e00-\u9fff\u3400-\u4dbf]", t):
        return default_cjk or "Chinese (Simplified)"
    if _GREEK.search(t):
        return "Greek"
    if _ARABIC.search(t):
        return "Arabic"
    if _HEBREW.search(t):
        return "Hebrew"
    if _DEVANAGARI.search(t):
        return "Hindi"
    if _THAI.search(t):
        return "Thai"
    if _CYRILLIC.search(t):
        if _UKRAINIAN.search(t):
            return "Ukrainian"
        low = t.lower()
        if any(w in low for w in _BULGARIAN_WORDS):
            return "Bulgarian"
        return "Russian"
    return _guess_latin(t)


# A camelCase boundary inside a letter run ("loveHyprland",
# "whatIespeciallylove") is the smoking gun for dropped word spaces: real
# English prose never glues words that way. Long all-letter runs and
# repeated 10+ letter runs are supporting signals (single ordinary words
# like "occasional" must not trigger on their own).
_CAMEL_JOIN = re.compile(r"[a-z][A-Z]")
_LONG_RUN = re.compile(r"[A-Za-z]{15,}")
_RUN10 = re.compile(r"[A-Za-z]{10,}")
_URL_LIKE = re.compile(r"https?://|www\.|@\w+\.\w+|/[A-Za-z0-9_.\-~]+/")


def looks_spaceless_english(text: str) -> bool:
    """True when Latin text is suspiciously missing word spaces.

    Returns False for CJK text (spaces not expected), short strings,
    normally-spaced prose, and URL/path-like strings a retry could not
    improve either.
    """
    t = (text or "").strip()
    if len(t) < 12:
        return False
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff\u3400-\u4dbf\uac00-\ud7af]", t):
        return False
    if not re.search(r"[A-Za-z]", t):
        return False
    if _URL_LIKE.search(t) and t.count(" ") < 2:
        return False
    if _CAMEL_JOIN.search(t):
        return True
    if len(_RUN10.findall(t)) >= 2:
        return True
    if _LONG_RUN.search(t):
        return True
    if " " in t:
        words = t.split()
        if len(words) >= 2:
            avg = sum(len(w.strip(".,!?;:()\"'")) for w in words) / len(words)
            if avg > 12:
                return True
        return False
    # No spaces at all in 12+ chars containing 12+ letters.
    return len(re.sub(r"[^A-Za-z]", "", t)) >= 12


def levenshtein_distance(a: str, b: str) -> int:
    """Levenshtein edit distance between two strings (Luna's ocr_text_diff).

    Used by the OCR text gate: a new result within N edits of the last
    committed line is OCR jitter, not new dialogue. Common affices are
    trimmed first (exact and cheap), and absurdly long remainders return
    a conservative upper bound so the gate can never hang.
    """
    a = a or ""
    b = b or ""
    if a == b:
        return 0
    # Exact affix trim: the DP then only sees the differing core.
    while a and b and a[0] == b[0]:
        a, b = a[1:], b[1:]
    while a and b and a[-1] == b[-1]:
        a, b = a[:-1], b[:-1]
    la, lb = len(a), len(b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    if la * lb > 4_000_000:
        # Distance can never exceed the longer remainder; textbox lines
        # never reach this branch, but the gate must stay bounded.
        return max(la, lb)
    if la > lb:
        a, b, la, lb = b, a, lb, la
    prev = list(range(la + 1))
    for j in range(1, lb + 1):
        cur = [j] + [0] * la
        bj = b[j - 1]
        for i in range(1, la + 1):
            cur[i] = min(prev[i] + 1,          # deletion
                         cur[i - 1] + 1,      # insertion
                         prev[i - 1] + (a[i - 1] != bj))  # substitution
        prev = cur
    return prev[la]
