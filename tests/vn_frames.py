"""Shared VN-frame rendering for the E2E tests and the benchmark script.

Pure helpers, no pytest — importable from ``tests.test_vn_e2e`` and from
``scripts/benchmark.py`` alike, so the frames measured by the benchmark
are pixel-identical to the frames the tests assert on.
"""
import io
import os
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
TEXTBOX = (80, 560, 1120, 120)   # x, y, w, h of the dark plate
NAMEPLATE = (80, 512, 240, 48)   # attached directly above the textbox
LINE1 = "今日はとても良い天気ですね。"
LINE2 = "ご飯を食べに行きましょう。"
NAME = "アリス"
EN_LINE = "It's a beautiful day today, isn't it?"
TR_LINE = "Bugün hava çok güzel, değil mi?"
KO_LINE = "소녀는 조용히 미소 지었다."

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _font(path: str | None, size: int):
    if path is None:
        return None
    key = (path, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(path, size)
    return _FONT_CACHE[key]


def _vn_frame(text: str = "", *, font_path: str | None = None,
              reveal: int | None = None, splash: bool = False,
              name: str = NAME) -> bytes:
    """Render a VN frame: art, sprite, nameplate, dark textbox with text.

    ``reveal=N`` draws only the first N characters (typewriter reveal);
    without a font the same number of synthetic glyph blocks is drawn so
    reveal frames still differ byte-for-byte. ``splash=True`` draws no
    textbox at all (title screen / event CG).
    """
    t = text if reveal is None else text[:reveal]
    # Vertical-gradient "sky" background (all pixels stay above the
    # detect_textbox darkness threshold so only plates are detected).
    rows = np.linspace(0.0, 1.0, H)[:, None, None]
    top = np.array([70, 90, 130], dtype=np.float64)
    bottom = np.array([185, 200, 220], dtype=np.float64)
    arr = np.broadcast_to((1 - rows) * top + rows * bottom, (H, W, 3))
    img = Image.fromarray(np.round(arr).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img)
    # Character sprite: bright silhouette in the upper half (a distractor
    # that region detection must ignore).
    draw.ellipse((430, 150, 850, 540), fill=(196, 148, 160),
                 outline=(120, 90, 100), width=6)
    draw.ellipse((560, 110, 720, 240), fill=(220, 170, 180))
    # Bright window/light block, VN-room style (upper half only).
    draw.rectangle((60, 60, 300, 260), fill=(225, 232, 240),
                   outline=(140, 150, 160), width=4)
    if not splash:
        # Nameplate touches the textbox, exactly like a real VN plate.
        # Region tuples are (x, y, w, h); ImageDraw wants corners.
        nx, ny, nw, nh = NAMEPLATE
        draw.rectangle((nx, ny, nx + nw, ny + nh), fill=(24, 26, 34))
        tx, ty, tw, th = TEXTBOX
        draw.rectangle((tx, ty, tx + tw, ty + th), fill=(16, 18, 24))
        font = _font(font_path, 28)
        if font is not None:
            draw.text((NAMEPLATE[0] + 24, NAMEPLATE[1] + 8), name,
                      font=font, fill=(240, 240, 235))
        if t:
            font = _font(font_path, 40)
            if font is not None:
                draw.text((TEXTBOX[0] + 40, TEXTBOX[1] + 36), t,
                          font=font, fill=(240, 240, 235))
            else:  # font-less fallback: one glyph block per character
                for i in range(len(t)):
                    gx = TEXTBOX[0] + 40 + i * 40
                    draw.rectangle((gx, TEXTBOX[1] + 36, gx + 24,
                                    TEXTBOX[1] + 64), fill=(240, 240, 235))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def text_strip(line: str, style: str = "darkbox", font_path: str | None = None,
               size: int = 44) -> bytes:
    """A bare textbox strip for engine-level benchmarks.

    ``darkbox`` is white text on a near-black plate (classic VN textbox);
    ``aa`` is white text with a black outline on a gray background
    (Ace-Attorney dialogue style). Without a font the darkbox style falls
    back to synthetic glyph blocks, one per character.
    """
    aa = style == "aa"
    img = Image.new("RGB", (1120, 160), (36, 40, 52) if not aa else (122, 130, 142))
    draw = ImageDraw.Draw(img)
    font = _font(font_path, size)
    if font is not None:
        draw.text((40, 52), line, font=font, fill=(240, 240, 235),
                  stroke_width=3, stroke_fill=(0, 0, 0) if aa else None)
    else:
        for i in range(len(line)):
            draw.rectangle((40 + i * 40, 52, 40 + i * 40 + 24, 80),
                            fill=(240, 240, 235))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _bgrx(png: bytes) -> tuple[bytes, int, int]:
    """PNG -> tightly packed BGRx raw frame, as the portal delivers it."""
    with Image.open(io.BytesIO(png)) as img:
        rgb = img.convert("RGB")
        w, h = rgb.size
        bgr = np.asarray(rgb)[:, :, ::-1]
        bgrx = np.dstack([bgr, np.full((h, w), 255, np.uint8)])
        return np.ascontiguousarray(bgrx).tobytes(), w, h


def _window_envelope(png: bytes) -> dict:
    """Pinned-window portal frame envelope (window-local region coords)."""
    return {"frame": _bgrx(png), "source_type": "window"}


def _candidate_fonts() -> list[Path]:
    out: list[Path] = []
    env = os.environ.get("CRESCENT_TEST_CJK_FONT")
    if env:
        p = Path(env)
        out.extend(sorted(p.glob("*")) if p.is_dir() else [p])
    try:
        hit = subprocess.run(
            ["fc-match", "-f", "%{file}", "Noto Sans CJK JP"],
            capture_output=True, text=True, timeout=10, check=False).stdout.strip()
        if hit:
            out.append(Path(hit))
    except Exception:
        pass
    try:
        listing = subprocess.run(["fc-list", ":lang=ja", "file"],
                                 capture_output=True, text=True,
                                 timeout=10, check=False).stdout
        for line in listing.splitlines()[:12]:
            p = line.strip().rstrip(":")
            if p:
                out.append(Path(p))
    except Exception:
        pass
    out.extend(Path("/usr/share/fonts/opentype/noto").glob("*[Cc][Jj][Kk]*"))
    out.extend(Path.home().glob(".fonts/*.tt?"))
    seen: set[Path] = set()
    uniq: list[Path] = []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def _find_cjk_font() -> str | None:
    """First candidate that actually loads and has CJK glyph metrics."""
    for p in _candidate_fonts():
        try:
            font = ImageFont.truetype(str(p), 40)
            left, _top, right, _bottom = font.getbbox("今日は")
            if right - left > 4:
                return str(p)
        except Exception:
            continue
    return None
