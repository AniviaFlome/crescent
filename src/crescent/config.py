"""App config + generic profiles. Stdlib only, no game presets."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(base) / "crescent"


def profiles_dir() -> Path:
    return config_dir() / "profiles"


@dataclass
class Region:
    x: int = 0
    y: int = 0
    w: int = 800
    h: int = 200

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (int(self.x), int(self.y), int(self.w), int(self.h))

    def valid(self) -> bool:
        return self.w > 10 and self.h > 10


@dataclass
class AppConfig:
    # Translation
    src_lang: str = "Japanese"
    dst_lang: str = "English"
    auto_detect_lang: bool = True
    interval_ms: int = 600
    ocr_engine: str = "auto"  # auto | rapid | manga
    ocr_cls_enabled: bool = False  # direction classifier: slow, only for vertical text
    ocr_rec_model: str = ""  # auto by src lang | english | bundled | custom .onnx path
    ocr_max_side: int = 1280  # longest side handed to detection (downscale-only cap)
    ocr_det_limit: int = 960  # detector long-side target; raise if tiny text is missed
    ocr_threads: int = 0  # onnxruntime intra-op threads; 0 = all CPU cores
    ocr_reuse_threshold: float = 0.9  # skip re-translate when OCR text is this similar; 0 = off
    translators: list[str] = field(default_factory=lambda: ["google"])
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = "milmmt-46-1b"
    ollama_num_predict: int = 512
    deepl_api_key: str = ""
    openai_endpoint: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    libre_host: str = "http://127.0.0.1:5000"
    use_trans_cache: bool = True
    request_interval: float = 0.0
    context_lines: int = 5
    # Text processing (Luna pre/post chain toggles)
    tp_remove_controls: bool = True
    tp_normalize_unicode: bool = True
    tp_strip_html: bool = True
    tp_strip_braces: bool = True
    tp_collapse_newlines: bool = True
    tp_dedup: bool = True
    clipboard_auto_output: str = "off"  # off | translation | original | both
    history_autosave: bool = True

    # Hotkeys
    global_hotkey: bool = False  # opt-in: portal GlobalShortcuts (shows a dialog once)
    hotkey_trigger: str = "F8"

    # Overlay (legacy keys kept for migration)
    overlay_opacity: float = 0.92
    overlay_font_pt: int = 14
    overlay_mode: str = "translation"  # translation | bilingual | source
    overlay_anchor: str = "above"  # above | below | top | bottom | manual
    overlay_offset_x: int = 0
    overlay_offset_y: int = -12
    overlay_max_width_pct: int = 60
    overlay_max_lines: int = 4
    overlay_plate_opacity: float = 0.72
    overlay_text_opacity: float = 1.0
    overlay_click_through: bool = True
    overlay_hide_on_blur: bool = True
    overlay_monitor: str = "auto"
    overlay_fade_ms: int = 120

    # Capture / UI
    capture_backend: str = "auto"  # auto | portal | grim | mss
    show_ocr_boxes: bool = True
    history_limit: int = 200
    start_minimized: bool = False
    onboarding_done: bool = False
    theme: str = "mocha"  # mocha | macchiato | frappe | latte | system
    accent: str = "mauve"
    active_profile: str = "default"

    # -- persistence -------------------------------------------------------
    @classmethod
    def load(cls) -> "AppConfig":
        p = config_dir() / "config.json"
        if not p.exists():
            return cls()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        if not isinstance(data, dict):
            return cls()
        cfg = cls()
        for k, v in data.items():
            if not hasattr(cfg, k):
                continue
            default = getattr(cfg, k)
            try:
                if isinstance(default, bool):
                    v = bool(v)
                elif isinstance(default, int):
                    v = int(v)
                elif isinstance(default, float):
                    v = float(v)
                elif isinstance(default, list):
                    if isinstance(v, str):
                        v = [s.strip() for s in v.split(",") if s.strip()]
                    if not isinstance(v, list):
                        continue
                    v = [str(x) for x in v]
                elif isinstance(default, str):
                    if not isinstance(v, str):
                        continue
                setattr(cfg, k, v)
            except (TypeError, ValueError):
                continue
        # Legacy overlay opacity -> plate opacity.
        if "overlay_plate_opacity" not in data and "overlay_opacity" in data:
            try:
                cfg.overlay_plate_opacity = float(data["overlay_opacity"])
            except (TypeError, ValueError):
                pass
        return cfg

    def save(self) -> None:
        d = config_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / "config.json").write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")

    # -- effective per-profile values -------------------------------------
    def src_for(self, profile: "Profile") -> str:
        return profile.src_lang or self.src_lang

    def dst_for(self, profile: "Profile") -> str:
        return profile.dst_lang or self.dst_lang

    def interval_for(self, profile: "Profile") -> int:
        return int(profile.interval_ms or self.interval_ms)

    @classmethod
    def from_dict(cls, data: dict) -> "AppConfig":
        cfg = cls()
        for k, v in (data or {}).items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
        return cfg


@dataclass
class Profile:
    name: str = "default"
    region: Region = field(default_factory=Region)
    # Empty / zero means "inherit the global AppConfig value".
    src_lang: str = ""
    dst_lang: str = ""
    interval_ms: int = 0
    overlay_anchor: str = ""
    overlay_offset_x: int | None = None
    overlay_offset_y: int | None = None
    last_used: float = 0.0

    def path(self) -> Path:
        return profiles_dir() / f"{self.name}.json"

    def valid(self) -> bool:
        return self.region.valid()

    def save(self) -> None:
        profiles_dir().mkdir(parents=True, exist_ok=True)
        data = {
            "name": self.name,
            "region": asdict(self.region),
            "src_lang": self.src_lang,
            "dst_lang": self.dst_lang,
            "interval_ms": self.interval_ms,
            "overlay_anchor": self.overlay_anchor,
            "overlay_offset_x": self.overlay_offset_x,
            "overlay_offset_y": self.overlay_offset_y,
            "last_used": self.last_used,
        }
        self.path().write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, name: str) -> "Profile":
        p = profiles_dir() / f"{name}.json"
        if not p.exists():
            return cls(name=name)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return cls(name=name)
        if not isinstance(data, dict):
            return cls(name=name)
        r = data.get("region", {}) or {}
        try:
            region = Region(
                x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                w=int(r.get("w", 800)), h=int(r.get("h", 200)))
        except (TypeError, ValueError):
            region = Region()
        try:
            interval = int(data.get("interval_ms", 0) or 0)
        except (TypeError, ValueError):
            interval = 0
        return cls(
            name=str(data.get("name", name) or name),
            region=region,
            src_lang=str(data.get("src_lang", "") or ""),
            dst_lang=str(data.get("dst_lang", "") or ""),
            interval_ms=interval,
            overlay_anchor=str(data.get("overlay_anchor", "") or ""),
            overlay_offset_x=_opt_int(data.get("overlay_offset_x")),
            overlay_offset_y=_opt_int(data.get("overlay_offset_y")),
            last_used=float(data.get("last_used", 0.0) or 0.0),
        )

    @classmethod
    def from_dict(cls, data: dict) -> "Profile":
        r = (data or {}).get("region", {}) or {}
        return cls(
            name=str(data.get("name", "default") or "default"),
            region=Region(
                x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                w=int(r.get("w", 800)), h=int(r.get("h", 200))),
            src_lang=str(data.get("src_lang", "") or ""),
            dst_lang=str(data.get("dst_lang", "") or ""),
            interval_ms=int(data.get("interval_ms", 0) or 0),
            overlay_anchor=str(data.get("overlay_anchor", "") or ""),
            overlay_offset_x=_opt_int(data.get("overlay_offset_x")),
            overlay_offset_y=_opt_int(data.get("overlay_offset_y")),
            last_used=float(data.get("last_used", 0.0) or 0.0),
        )

    @classmethod
    def list_names(cls) -> list[str]:
        d = profiles_dir()
        if not d.exists():
            return ["default"]
        names = sorted(p.stem for p in d.glob("*.json"))
        return names or ["default"]


def _opt_int(value) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
