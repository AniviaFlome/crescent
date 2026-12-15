"""Tesseract OCR backend (CLI subprocess, no new python dep).

Uses the `tesseract` binary if present (nixos: tesseract package).
Latin + CJK traineddata handled via `lang` arg (jpn/eng/chi_sim/...).
Returns boxes in image coords when TSV output is parseable.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


def available() -> bool:
    return shutil.which("tesseract") is not None


def langs_available() -> list[str]:
    if not available():
        return []
    try:
        p = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                           text=True, timeout=10, check=False)
        out = (p.stdout or "") + "\n" + (p.stderr or "")
        langs = []
        for line in out.splitlines():
            s = line.strip()
            if s and not s.startswith("List") and "(" not in s:
                langs.append(s)
        return langs
    except Exception:
        return []


class TesseractEngine:
    def __init__(self, lang: str = "jpn+eng", psm: int = 6, timeout: float = 30.0):
        self.lang = lang or "jpn+eng"
        self.psm = int(psm)
        self.timeout = timeout

    def recognize(self, image) -> tuple[list[str], list, float]:
        """Return (lines, boxes[x,y,w,h], confidence).

        Accepts PNG bytes or a raw/ndarray/PIL frame; raw inputs are encoded
        to PNG lazily only when the tesseract subprocess is actually run.
        """
        if image is None:
            return [], [], 0.0
        if not available():
            return [], [], 0.0
        if isinstance(image, (bytes, bytearray)):
            png = bytes(image)
        else:
            from ..capture.region import image_to_png
            png = image_to_png(image)
            if not png:
                return [], [], 0.0
        if not png:
            return [], [], 0.0
        tmp = None
        tsv = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
                f.write(png)
                tmp = f.name
            tsv = tmp + ".tsv"
            subprocess.run(
                ["tesseract", tmp, tmp, "-l", self.lang, "--psm", str(self.psm), "tsv"],
                capture_output=True, text=True, timeout=self.timeout, check=False)
            txt_path = Path(tmp + ".txt")
            lines: list[str] = []
            if txt_path.exists():
                lines = [ln.strip() for ln in txt_path.read_text(
                    encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
                try:
                    txt_path.unlink(missing_ok=True)
                except Exception:
                    pass
            boxes: list = []
            confs: list[float] = []
            line_words: dict[tuple[int, int, int], list[str]] = {}
            line_boxes: dict[tuple[int, int, int], list[float]] = {}
            tsv_path = Path(tsv)
            if tsv_path.exists():
                try:
                    rows = tsv_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                    if rows:
                        head = rows[0].split("\t")
                        idx = {h: i for i, h in enumerate(head)}
                        for row in rows[1:]:
                            cols = row.split("\t")
                            try:
                                if len(cols) < 12:
                                    continue
                                if int(cols[idx.get("level", 0)] or 0) != 5:
                                    continue
                                conf = float(cols[idx.get("conf", 10)] or -1)
                                txt = cols[idx.get("text", 11)] if len(cols) > 11 else ""
                                word = txt.strip()
                                if not word or conf < 0:
                                    continue
                                l = float(int(cols[idx["left"]]))
                                t = float(int(cols[idx["top"]]))
                                w = float(int(cols[idx["width"]]))
                                h = float(int(cols[idx["height"]]))
                                confs.append(conf / 100.0)
                                key = (
                                    int(cols[idx.get("block_num", 2)] or 0),
                                    int(cols[idx.get("par_num", 3)] or 0),
                                    int(cols[idx.get("line_num", 4)] or 0),
                                )
                                line_words.setdefault(key, []).append(word)
                                r, b = l + w, t + h
                                prev = line_boxes.get(key)
                                if prev is None:
                                    line_boxes[key] = [l, t, r, b]
                                else:
                                    prev[0] = min(prev[0], l)
                                    prev[1] = min(prev[1], t)
                                    prev[2] = max(prev[2], r)
                                    prev[3] = max(prev[3], b)
                            except Exception:
                                continue
                finally:
                    try:
                        tsv_path.unlink(missing_ok=True)
                    except Exception:
                        pass
            if line_words:
                ordered_keys = sorted(line_words.keys())
                if not lines:
                    lines = [" ".join(line_words[k]) for k in ordered_keys]
                boxes = [
                    (
                        line_boxes[k][0],
                        line_boxes[k][1],
                        max(0.0, line_boxes[k][2] - line_boxes[k][0]),
                        max(0.0, line_boxes[k][3] - line_boxes[k][1]),
                    )
                    for k in ordered_keys
                    if k in line_boxes
                ]
            conf = sum(confs) / len(confs) if confs else (0.7 if lines else 0.0)
            return lines, boxes, float(max(0.0, min(1.0, conf)))
        except Exception:
            return [], [], 0.0
        finally:
            if tmp:
                for p in (Path(tmp), Path(tmp + ".tsv"), Path(tmp + ".txt")):
                    try:
                        p.unlink(missing_ok=True)
                    except Exception:
                        pass

    def warmup(self) -> bool:
        return available()
