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


CLEAN_STYLES = ("darkbox", "aa")
COMPLEX_STYLES = ("translucent", "busy_bg", "multiline", "small_lowcontrast")
ALL_STYLES = CLEAN_STYLES + COMPLEX_STYLES


def _busy_cg_background(w: int, h: int, seed: int = 1337) -> Image.Image:
    """Deterministic busy game-CG background with gradients, shapes, and noise."""
    rng = np.random.default_rng(seed)
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    r = 75 + 115 * x + 45 * np.sin(y * 9.0 + x * 4.0)
    g = 85 + 95 * (1.0 - y) + 40 * np.cos(x * 11.0 - y * 5.0)
    b = 110 + 90 * y + 35 * np.sin((x + y) * 10.0)
    noise = rng.integers(-18, 19, size=(h, w, 3), dtype=np.int16)
    arr = np.clip(np.dstack([r, g, b]) + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, "RGB")
    draw = ImageDraw.Draw(img)
    # Overlapping bright/dark geometric "foliage / architecture / light shafts"
    for _ in range(18):
        x0 = int(rng.integers(-40, w))
        y0 = int(rng.integers(-20, h))
        x1 = x0 + int(rng.integers(45, 220))
        y1 = y0 + int(rng.integers(30, 140))
        color = tuple(int(c) for c in rng.integers(35, 240, size=3))
        if rng.random() < 0.5:
            draw.polygon([(x0, y1), ((x0 + x1) // 2, y0), (x1, y1)], fill=color)
        else:
            draw.ellipse((x0, y0, x1, y1), fill=color)
    for _ in range(10):
        x0 = int(rng.integers(0, w))
        x1 = x0 + int(rng.integers(-160, 160))
        color = tuple(int(c) for c in rng.integers(150, 255, size=3))
        draw.line((x0, 0, x1, h), fill=color, width=int(rng.integers(2, 6)))
    return img


def _vn_frame_complex(text: str = "", *, font_path: str | None = None,
                      name: str = NAME, seed: int = 2026) -> bytes:
    """Render a harder 1280x720 VN frame: busy CG art + translucent textbox."""
    bg = _busy_cg_background(W, H, seed=seed).convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    # Upper-right HUD badge distractor
    odraw.rectangle((W - 260, 24, W - 24, 72), fill=(20, 24, 34, 200),
                    outline=(220, 200, 140, 220), width=2)
    # Translucent nameplate + textbox (dark enough for detect_textbox, still textured)
    nx, ny, nw, nh = NAMEPLATE
    odraw.rectangle((nx, ny, nx + nw, ny + nh), fill=(18, 22, 32, 210),
                    outline=(140, 160, 190, 180), width=2)
    tx, ty, tw, th = TEXTBOX
    odraw.rectangle((tx, ty, tx + tw, ty + th), fill=(12, 16, 26, 205),
                    outline=(160, 175, 200, 190), width=2)
    img = Image.alpha_composite(bg, overlay).convert("RGB")
    draw = ImageDraw.Draw(img)
    font_name = _font(font_path, 28)
    if font_name is not None:
        draw.text((nx + 24, ny + 8), name, font=font_name, fill=(242, 236, 215))
    if text:
        font = _font(font_path, 38)
        if font is not None:
            draw.text((tx + 40, ty + 36), text, font=font,
                      fill=(245, 245, 240), stroke_width=2, stroke_fill=(8, 10, 14))
        else:
            for i in range(len(text)):
                gx = tx + 40 + i * 40
                draw.rectangle((gx, ty + 36, gx + 24, ty + 64), fill=(245, 245, 240))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def text_strip(line: str, style: str = "darkbox", font_path: str | None = None,
               size: int = 44) -> bytes:
    """A textbox strip for engine-level benchmarks.

    Clean styles (pixel-stable for tests):
    - ``darkbox``: white text on a near-black plate (classic VN textbox).
    - ``aa``: white text with a black outline on a gray background.

    Complex styles (deterministic procedural backgrounds / layouts):
    - ``translucent``: semi-transparent dark plate over a busy CG scene.
    - ``busy_bg``: outlined text directly over a busy patterned scene.
    - ``multiline``: 2-3 wrapped lines on a translucent plate over busy art.
    - ``small_lowcontrast``: smaller muted text on a textured gradient panel.
    """
    if style in ("darkbox", "aa"):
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

    # Deterministic per-line seed so each sample gets distinct yet reproducible art.
    seed = (sum(ord(c) * (idx + 1) for idx, c in enumerate(line)) + len(style) * 97) % 100_000

    if style == "translucent":
        bg = _busy_cg_background(1120, 160, seed=seed).convert("RGBA")
        plate = Image.new("RGBA", (1120, 160), (0, 0, 0, 0))
        pdraw = ImageDraw.Draw(plate)
        pdraw.rectangle((14, 14, 1106, 146), fill=(18, 22, 34, 165),
                        outline=(190, 200, 220, 180), width=2)
        img = Image.alpha_composite(bg, plate).convert("RGB")
        draw = ImageDraw.Draw(img)
        font = _font(font_path, size)
        if font is not None:
            draw.text((42, 54), line, font=font, fill=(10, 12, 18))
            draw.text((40, 52), line, font=font, fill=(244, 244, 240),
                      stroke_width=1, stroke_fill=(12, 14, 20))
        else:
            for i in range(len(line)):
                draw.rectangle((40 + i * 40, 52, 40 + i * 40 + 24, 80),
                               fill=(244, 244, 240))
    elif style == "busy_bg":
        img = _busy_cg_background(1120, 160, seed=seed + 17)
        draw = ImageDraw.Draw(img)
        font = _font(font_path, size)
        if font is not None:
            draw.text((40, 52), line, font=font, fill=(250, 248, 240),
                      stroke_width=3, stroke_fill=(10, 10, 14))
        else:
            for i in range(len(line)):
                draw.rectangle((40 + i * 40, 52, 40 + i * 40 + 24, 80),
                               fill=(250, 248, 240), outline=(10, 10, 14))
    elif style == "multiline":
        lines = [ln for ln in line.splitlines() if ln.strip()] or [line]
        h = max(220, 56 + len(lines) * 58)
        bg = _busy_cg_background(1120, h, seed=seed + 31).convert("RGBA")
        plate = Image.new("RGBA", (1120, h), (0, 0, 0, 0))
        pdraw = ImageDraw.Draw(plate)
        pdraw.rectangle((14, 14, 1106, h - 14), fill=(16, 20, 30, 185),
                        outline=(160, 175, 195, 180), width=2)
        img = Image.alpha_composite(bg, plate).convert("RGB")
        draw = ImageDraw.Draw(img)
        font = _font(font_path, min(size, 36))
        y = 32
        for ln in lines:
            if font is not None:
                draw.text((40, y), ln, font=font, fill=(242, 242, 236),
                          stroke_width=2, stroke_fill=(8, 10, 16))
            else:
                for i in range(len(ln)):
                    draw.rectangle((40 + i * 32, y, 40 + i * 32 + 20, y + 24),
                                   fill=(242, 242, 236))
            y += 54
    elif style == "small_lowcontrast":
        w, h = 1120, 120
        rng = np.random.default_rng(seed + 53)
        grad = np.linspace(68.0, 102.0, w, dtype=np.float32)[None, :]
        base = np.broadcast_to(grad, (h, w))
        noise = rng.integers(-8, 9, size=(h, w), dtype=np.int16)
        r = np.clip(base + noise - 4, 0, 255).astype(np.uint8)
        g = np.clip(base + noise, 0, 255).astype(np.uint8)
        b = np.clip(base + noise + 10, 0, 255).astype(np.uint8)
        img = Image.fromarray(np.dstack([r, g, b]), "RGB")
        draw = ImageDraw.Draw(img)
        for y_line in range(0, h, 4):
            draw.line((0, y_line, w, y_line), fill=(72, 78, 88), width=1)
        font = _font(font_path, min(size, 24))
        if font is not None:
            draw.text((36, 44), line, font=font, fill=(195, 202, 214))
        else:
            for i in range(len(line)):
                draw.rectangle((36 + i * 24, 44, 36 + i * 24 + 14, 62),
                               fill=(195, 202, 214))
    else:
        raise ValueError(f"unknown text_strip style: {style!r}")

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
