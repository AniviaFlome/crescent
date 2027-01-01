"""Recognition-model presets: bundled + downloadable presets.

Root cause this exists for: the bundled ``ch_PP-OCRv4_rec`` charset has no
space character, so English words run together,
and it drops Japanese kana and all hangul below its score cutoff. The
english preset restores word spaces; v5 reads kana; korean
reads hangul; the v6/v5-server tiers trade latency for precision. Models
are fetched once into the XDG cache and every failure — offline, bad
file, shape mismatch — falls back to the bundled model, never raising.
"""
from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

_MAX_DOWNLOAD_BYTES = 256 * 1024 * 1024  # 256 MiB upper safety cap

PRESETS = {
    "english": {
        # PP-OCRv5 mobile English rec: spaces
        # decode correctly, unlike the bundled ch model's spaceless charset.
        # Dict comes from monkt/paddleocr-onnx (the only published file that
        # matches this model's 438-class output; verified empirically).
        "onnx_url": ("https://huggingface.co/PaddlePaddle/"
                     "en_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.onnx"),
        "dict_url": ("https://huggingface.co/monkt/paddleocr-onnx/resolve/main/"
                     "languages/english/dict.txt"),
        "onnx_file": "en_PP-OCRv5_mobile_rec.onnx",
        "dict_file": "en_PP-OCRv5_dict.txt",
        "onnx_sha256": "b5f833dfc5d0eb71da397b4efa06ebeee9b431b690a47d6af40d77d8eabc557f",
        "dict_sha256": "e025a66d31f327ba0c232e03f407ae8d105e1e709e7ccb3f408aa778c24e70d6",
        "tag": "en",
        "min_onnx_bytes": 5_000_000,
        "min_dict_lines": 200,
    },
    "v5": {
        # PP-OCRv5 mobile multilingual rec: one model covering simplified
        # and traditional Chinese, English, Japanese and pinyin. Reads the
        # Japanese kana the bundled ch_PP-OCRv4 rec drops below its score
        # cutoff,
        # at the same measured rec speed. Dict is the official charset from
        # the PaddleOCR repo — version-named upstream (ppocrv6 has its own
        # file), so the URL is stable; the model card's inference.yml embeds
        # the same 18,383-char list.
        "onnx_url": ("https://huggingface.co/PaddlePaddle/"
                     "PP-OCRv5_mobile_rec_onnx/resolve/main/inference.onnx"),
        "dict_url": ("https://raw.githubusercontent.com/PaddlePaddle/"
                     "PaddleOCR/main/ppocr/utils/dict/ppocrv5_dict.txt"),
        "onnx_file": "PP-OCRv5_mobile_rec.onnx",
        "dict_file": "PP-OCRv5_rec_dict.txt",
        "onnx_sha256": "da72dc72ca4dc220df0dfde68c1dedc31c58d3e76a25871122e5056227d50092",
        "dict_sha256": "d1979e9f794c464c0d2e0b70a7fe14dd978e9dc644c0e71f14158cdf8342af1b",
        "tag": "v5",
        "min_onnx_bytes": 15_000_000,
        "min_dict_lines": 18_383,
    },
    "v5-server": {
        # PP-OCRv5 server rec: the high-precision tier (Paddle rates it
        # 86.4% vs 81.3% mobile rec accuracy). On clean VN renders it only
        # matches the mobile model at ~2x
        # latency, so it stays an explicit choice, not an auto upgrade.
        # Same 18,383-char charset as the v5 mobile model.
        "onnx_url": ("https://huggingface.co/PaddlePaddle/"
                     "PP-OCRv5_server_rec_onnx/resolve/main/inference.onnx"),
        "dict_url": ("https://raw.githubusercontent.com/PaddlePaddle/"
                     "PaddleOCR/main/ppocr/utils/dict/ppocrv5_dict.txt"),
        "onnx_file": "PP-OCRv5_server_rec.onnx",
        "dict_file": "PP-OCRv5_rec_dict.txt",
        "onnx_sha256": "d9dc333c9c7b042c6dffb8e33d72b6f65c9c1d463d0a3c2f78174fea55e94752",
        "dict_sha256": "d1979e9f794c464c0d2e0b70a7fe14dd978e9dc644c0e71f14158cdf8342af1b",
        "tag": "v5-server",
        "min_onnx_bytes": 80_000_000,
        "min_dict_lines": 18_383,
    },
    "v6-small": {
        # PP-OCRv6 small: newest generation. Slightly better than v5
        # mobile on JP/EN at the same warm latency
        #, making it the high-precision choice that stays
        # real-time. Shares the v6 dict with v6-medium. v6's "any
        # language" marketing does not include hangul, so
        # Korean still auto-selects the dedicated korean model.
        "onnx_url": ("https://huggingface.co/PaddlePaddle/"
                     "PP-OCRv6_small_rec_onnx/resolve/main/inference.onnx"),
        "dict_url": ("https://raw.githubusercontent.com/PaddlePaddle/"
                     "PaddleOCR/main/ppocr/utils/dict/ppocrv6_dict.txt"),
        "onnx_file": "PP-OCRv6_small_rec.onnx",
        "dict_file": "PP-OCRv6_rec_dict.txt",
        "onnx_sha256": "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634",
        "dict_sha256": "b5f2bfe2bdd9448429e3e82b51c789775d9b42f2403d082b00662eb77e401c5d",
        "tag": "v6-small",
        "min_onnx_bytes": 20_000_000,
        "min_dict_lines": 18_708,
    },
    "v6-medium": {
        # PP-OCRv6 medium: the accuracy ceiling (0.997 JP / 1.000 EN
        # char-sim here, Paddle rates 83.2%) at ~2x latency — the pick
        # for stubborn fonts and tiny text.
        "onnx_url": ("https://huggingface.co/PaddlePaddle/"
                     "PP-OCRv6_medium_rec_onnx/resolve/main/inference.onnx"),
        "dict_url": ("https://raw.githubusercontent.com/PaddlePaddle/"
                     "PaddleOCR/main/ppocr/utils/dict/ppocrv6_dict.txt"),
        "onnx_file": "PP-OCRv6_medium_rec.onnx",
        "dict_file": "PP-OCRv6_rec_dict.txt",
        "onnx_sha256": "9c09abf0957f7968c7586464b7397b84ad2387a0497a351af40e9acc71b673ba",
        "dict_sha256": "b5f2bfe2bdd9448429e3e82b51c789775d9b42f2403d082b00662eb77e401c5d",
        "tag": "v6-medium",
        "min_onnx_bytes": 75_000_000,
        "min_dict_lines": 18_708,
    },
    "korean": {
        # korean_PP-OCRv5_mobile: the only model in the family that reads
        # hangul.
        "onnx_url": ("https://huggingface.co/PaddlePaddle/"
                     "korean_PP-OCRv5_mobile_rec_onnx/resolve/main/inference.onnx"),
        "dict_url": ("https://raw.githubusercontent.com/PaddlePaddle/"
                     "PaddleOCR/main/ppocr/utils/dict/ppocrv5_korean_dict.txt"),
        "onnx_file": "korean_PP-OCRv5_mobile_rec.onnx",
        "dict_file": "korean_PP-OCRv5_rec_dict.txt",
        "onnx_sha256": "92f0b7785e64fc9090106a241cf4c1eb97472824558272751b88a2a4476d3a08",
        "dict_sha256": "a88071c68c01707489baa79ebe0405b7beb5cca229f4fc94cc3ef992328802d7",
        "tag": "korean",
        "min_onnx_bytes": 13_000_000,
        "min_dict_lines": 11_945,
    },
}

#: Source-language names that use the Latin script (case-insensitive match
#: against the profile's src_lang). Everything else keeps the bundled model.
LATIN_LANGS = frozenset({
    "english", "french", "german", "spanish", "italian", "portuguese",
    "dutch", "polish", "turkish", "vietnamese", "indonesian", "malay",
    "swedish", "norwegian", "danish", "finnish", "czech", "slovak",
    "romanian", "hungarian", "croatian", "serbian (latin)", "latin",
})

#: Source languages the multilingual PP-OCRv5 rec model covers better than
#: the bundled ch_PP-OCRv4 (kana for Japanese; the v5 zh generation for
#: both Chinese scripts). Korean auto-selects the dedicated korean preset:
#: the multilingual v5 has no hangul and neither does v6.
V5_LANGS = frozenset({"japanese", "chinese (simplified)",
                      "chinese (traditional)"})
KO_LANGS = frozenset({"korean"})


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "crescent" / "models"


def select_preset(setting: str | None, src_lang: str | None) -> str:
    """Map the ``ocr_rec_model`` setting and source language to a selection.

    Returns a preset name or a filesystem path for custom models. Pure
    function with no I/O.
    """
    s = (setting or "").strip()
    if not s or s.lower() == "auto":
        low = (src_lang or "").strip().lower()
        if low in LATIN_LANGS:
            return "english"
        if low in V5_LANGS or low in ("", "auto"):
            return "v5"
        if low in KO_LANGS:
            return "korean"
        return "bundled"
    low = s.lower()
    if low in ("bundled", "default", "cjk", "chinese", "japanese"):
        return "bundled"
    if low in PRESETS:
        return low
    return s  # custom path


def prepare_rec_model(selection: str) -> tuple[str, str | None, str | None]:
    """Resolve a selection into ``kind, model_path, keys_path``.

    Downloads presets on first use; any failure yields the bundled model.
    Never raises.
    """
    try:
        if selection in PRESETS:
            got = ensure_preset(selection)
            if got is None:
                return ("bundled", None, None)
            onnx, keys = got
            return (selection, str(onnx), str(keys))
        p = Path(selection).expanduser()
        if p.is_file():
            sidecar = p.with_suffix(".txt")
            keys = str(sidecar) if sidecar.is_file() else None
            return ("custom", str(p), keys)
        return ("bundled", None, None)
    except Exception:
        return ("bundled", None, None)


def engine_name_for(kind: str) -> str:
    if kind in PRESETS:
        return f"rapid-{PRESETS[kind]['tag']}"
    if kind == "custom":
        return "rapid-custom"
    return "rapid"


def ensure_preset(name: str) -> tuple[Path, Path] | None:
    """Download a preset into the cache if missing. Never raises."""
    try:
        spec = PRESETS[name]
    except KeyError:
        return None
    try:
        d = cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        onnx = d / spec["onnx_file"]
        keys = d / spec["dict_file"]
        onnx_sha = spec["onnx_sha256"]
        dict_sha = spec["dict_sha256"]
        if (_valid(onnx, spec["min_onnx_bytes"], onnx_sha)
                and _valid_dict(keys, spec["min_dict_lines"], dict_sha)):
            return (onnx, keys)
        try:
            from filelock import FileLock
            lock = FileLock(str(d / ".download.lock"))
        except Exception:
            lock = _null_lock()
        with lock:
            if (_valid(onnx, spec["min_onnx_bytes"], onnx_sha)
                    and _valid_dict(keys, spec["min_dict_lines"], dict_sha)):
                return (onnx, keys)
            if not _fetch(spec["onnx_url"], onnx, spec["min_onnx_bytes"],
                          expected_sha256=onnx_sha):
                return None
            if not _fetch_dict(spec["dict_url"], keys, spec["min_dict_lines"],
                               expected_sha256=dict_sha):
                try:
                    onnx.unlink(missing_ok=True)
                except Exception:
                    pass
                return None
            return (onnx, keys)
    except Exception:
        return None


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _valid(path: Path, minimum: int, expected_sha256: str = "") -> bool:
    try:
        if not path.is_file() or path.stat().st_size < minimum:
            return False
        return (not expected_sha256
                or _sha256_file(path).lower() == expected_sha256.lower())
    except Exception:
        return False


def _valid_dict(path: Path, minimum_lines: int = 200,
                expected_sha256: str = "") -> bool:
    try:
        if not path.is_file():
            return False
        raw = path.read_bytes()
        if (expected_sha256
                and hashlib.sha256(raw).hexdigest().lower() != expected_sha256.lower()):
            return False
        # The v5 English dict has no literal space line yet decodes spaces;
        # length is what distinguishes it from the incompatible 63/95-line
        # dicts that would silently misalign the 438-class output.
        return len(raw.decode("utf-8").splitlines()) >= minimum_lines
    except Exception:
        return False


def _fetch(
    url: str,
    dest: Path,
    minimum: int,
    *,
    max_bytes: int = _MAX_DOWNLOAD_BYTES,
    expected_sha256: str = "",
) -> bool:
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "crescent"})
        hasher = hashlib.sha256() if expected_sha256 else None
        total = 0
        with urllib.request.urlopen(req, timeout=90) as resp, tmp.open("wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    tmp.unlink(missing_ok=True)
                    return False
                f.write(chunk)
                if hasher is not None:
                    hasher.update(chunk)
        if total < minimum:
            tmp.unlink(missing_ok=True)
            return False
        if hasher is not None and hasher.hexdigest().lower() != expected_sha256.lower():
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(dest)
        return True
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def _fetch_dict(url: str, dest: Path, minimum_lines: int = 200,
                expected_sha256: str = "") -> bool:
    if not _fetch(url, dest, 32, expected_sha256=expected_sha256):
        return False
    if not _valid_dict(dest, minimum_lines, expected_sha256):
        try:
            dest.unlink(missing_ok=True)
        except Exception:
            pass
        return False
    return True


class _null_lock:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False
