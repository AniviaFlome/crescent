"""Online OCR engines (OCR.space, Google Cloud Vision).

Crescent is local-first: these exist for stubborn cases the local models
cannot read (blurry captures, exotic fonts), not for the poll loop. Every
capture is a network round trip, and free tiers rate-limit fast
(OCR.space: 500 requests/day) — pair them with manual OCR or a slow
interval.

Both engines return ([], [], 0.0) on any failure (missing key, HTTP
error, error payload) so the pipeline treats a failed call like an empty
read instead of crashing the worker.
"""
from __future__ import annotations

import base64
import json
import urllib.parse
import urllib.request

from ..languages import OCRSPACE_LANG as _LANG


def _png_payload(image) -> bytes | None:
    """PNG bytes for the service; raw frames encode lazily only here."""
    if isinstance(image, (bytes, bytearray)):
        return bytes(image)
    from ..capture.region import image_to_png
    return image_to_png(image)


def _multipart(fields: dict[str, str], boundary: str) -> bytes:
    parts: list[bytes] = []
    for key, value in fields.items():
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode())
        parts.append(value.encode())
        parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts)


class OcrSpaceEngine:
    name = "ocrspace"

    def __init__(self, api_key: str = "", src_lang: str = "Japanese",
                 timeout: float = 20.0):
        self.api_key = (api_key or "").strip()
        self.src_lang = src_lang or "Japanese"
        self.timeout = timeout

    @property
    def lang_code(self) -> str:
        return _LANG.get(self.src_lang, "auto")

    def available(self) -> bool:
        return bool(self.api_key)

    def recognize(self, image) -> tuple[list[str], list, float]:
        if not self.available():
            return [], [], 0.0
        try:
            png = _png_payload(image)
            if not png:
                return [], [], 0.0
            body = _multipart({
                "apikey": self.api_key,
                "language": self.lang_code,
                "OCREngine": "2",
                "scale": "true",
                "base64Image": "data:image/png;base64,"
                               + base64.b64encode(png).decode("ascii"),
            }, boundary="crescent-ocr-boundary")
            req = urllib.request.Request(
                "https://api.ocr.space/parse/image", data=body,
                headers={"Content-Type":
                         "multipart/form-data; boundary=crescent-ocr-boundary"})
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            if data.get("IsErroredOnProcessing") or data.get("OCRExitCode") != 1:
                return [], [], 0.0
            text = "\n".join((p or {}).get("ParsedText", "")
                             for p in data.get("ParsedResults") or [])
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            return lines, [], 0.0
        except Exception:
            return [], [], 0.0


class GoogleVisionEngine:
    name = "gvision"

    def __init__(self, api_key: str = "", timeout: float = 20.0):
        self.api_key = (api_key or "").strip()
        self.timeout = timeout

    def available(self) -> bool:
        return bool(self.api_key)

    def recognize(self, image) -> tuple[list[str], list, float]:
        if not self.available():
            return [], [], 0.0
        try:
            png = _png_payload(image)
            if not png:
                return [], [], 0.0
            payload = json.dumps({
                "requests": [{
                    "image": {"content":
                              base64.b64encode(png).decode("ascii")},
                    "features": [{"type": "TEXT_DETECTION"}],
                }]}).encode()
            url = "https://vision.googleapis.com/v1/images:annotate"
            req = urllib.request.Request(
                url,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "X-Goog-Api-Key": self.api_key,
                },
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            responses = data.get("responses") or [{}]
            first = responses[0] or {}
            if first.get("error"):
                return [], [], 0.0
            text = ((first.get("fullTextAnnotation") or {}).get("text") or "")
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            boxes = [self._bbox(first)] if lines else []
            return lines, boxes, 0.0
        except Exception:
            return [], [], 0.0

    @staticmethod
    def _bbox(annotation: dict) -> tuple[float, float, float, float]:
        polys = (annotation.get("textAnnotations") or [{}])[0]
        vertices = (polys.get("boundingPoly") or {}).get("vertices") or []
        xs = [float(v["x"]) for v in vertices if "x" in v]
        ys = [float(v["y"]) for v in vertices if "y" in v]
        if not xs or not ys:
            return (0.0, 0.0, 0.0, 0.0)
        x0, y0 = min(xs), min(ys)
        return (x0, y0, max(xs) - x0, max(ys) - y0)
