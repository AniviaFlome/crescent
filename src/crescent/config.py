"""App config + generic profiles. Stdlib only, no game presets."""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .atomicio import atomic_write_bytes, atomic_write_json

# API keys are encrypted at rest in config.json. The Fernet key lives in a
# separate 0600 file in the same directory; config.json can be copied,
# backed up or pasted into a bug report without leaking the keys.
_SECRET_FIELDS = ("ocrspace_api_key", "gvision_api_key",
                  "deepl_api_key", "openai_api_key")
_SECRET_PREFIX = "enc:v1:"
_SECRET_KEY_FILE = "secret.key"


def secrets_available() -> bool:
    """True when the optional ``cryptography`` dependency is importable."""
    try:
        from cryptography.fernet import Fernet  # noqa: F401
    except Exception:
        return False
    return True


def _secret_key(create: bool = False) -> bytes | None:
    try:
        from cryptography.fernet import Fernet
    except Exception:
        return None
    path = config_dir() / _SECRET_KEY_FILE
    try:
        if path.exists():
            key = path.read_bytes().strip()
            if key:
                return key
            if not create:
                return None
            # Empty/corrupt 0-byte key file: regenerate rather than leaking plaintext.
            new_key = Fernet.generate_key()
            atomic_write_bytes(path, new_key, mode=0o600)
            return new_key
    except OSError:
        return None
    if not create:
        return None
    key = Fernet.generate_key()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.write(fd, key)
            os.fsync(fd)
        finally:
            os.close(fd)
        return key
    except FileExistsError:
        try:
            existing = path.read_bytes().strip()
            return existing or key
        except OSError:
            return None
    except OSError:
        return None


def _encrypt_secret(value) -> str:
    text = str(value or "")
    if not text or text.startswith(_SECRET_PREFIX):
        return text
    key = _secret_key(create=True)
    if key is None:
        return text
    try:
        from cryptography.fernet import Fernet

        token = Fernet(key).encrypt(text.encode("utf-8")).decode("ascii")
        return _SECRET_PREFIX + token
    except Exception:
        return text


def _decrypt_secret(value) -> str:
    text = str(value or "")
    if not text.startswith(_SECRET_PREFIX):
        return text
    key = _secret_key(create=False)
    if key is None:
        return ""
    try:
        from cryptography.fernet import Fernet

        raw = Fernet(key).decrypt(text[len(_SECRET_PREFIX):].encode("ascii"))
        return raw.decode("utf-8")
    except Exception:
        # A missing/replaced key must not crash startup or leak the blob.
        return ""


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "crescent"


def profiles_dir() -> Path:
    return config_dir() / "profiles"


def _safe_profile_name(name: str) -> str:
    """Sanitize a profile name so its JSON path cannot escape profiles_dir()."""
    raw = str(name or "").strip()
    if (not raw or raw in (".", "..")
            or "/" in raw or "\\" in raw or "\x00" in raw
            or ".." in raw):
        return "default"
    return raw


def _profile_path(name: str) -> Path:
    base = profiles_dir()
    safe = _safe_profile_name(name)
    candidate = base / f"{safe}.json"
    try:
        resolved_base = base.resolve()
        if candidate.resolve().parent != resolved_base:
            return base / "default.json"
    except OSError:
        return base / "default.json"
    return candidate


def _clamp01(value, default: float) -> float:
    """Clamp a threshold to 0.0..1.0, falling back to `default` on garbage."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, v))


# Legacy mode ids stored by older Crescent configs; Luna's ids are canonical.
_MODE_ALIASES = {"periodic": "period", "image_update": "analysis"}


def _canon_mode(value: str) -> str:
    mode = str(value or "").strip().lower()
    return _MODE_ALIASES.get(mode, mode)


@dataclass
class Region:
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (int(self.x), int(self.y), int(self.w), int(self.h))

    def valid(self) -> bool:
        return self.w > 10 and self.h > 10


@dataclass
class AppConfig:
    # Translation (no defaults — user selects source/target explicitly)
    src_lang: str = ""
    dst_lang: str = ""
    auto_detect_lang: bool = True
    # Luna default 1.5 s; saved configs keep their own value.
    interval_ms: int = 1500
    ocr_engine: str = "auto"  # auto | rapid | manga | tesseract | ocrspace | gvision
    ocr_cls_enabled: bool = False  # direction classifier: slow, only for vertical text
    ocr_use_cuda: bool = False  # needs onnxruntime-gpu + NVIDIA; auto-degrades to CPU
    ocr_color_mode: str = "gray"  # gray | color | bright
    ocr_vertical_text: bool = False  # sort vertical Japanese columns right-to-left
    ocrspace_api_key: str = ""
    gvision_api_key: str = ""
    ocr_rec_model: str = ""  # auto by src lang | v5 | v5-server | v6-small | v6-medium | english | korean | bundled | custom .onnx path
    ocr_max_side: int = 1280  # longest side handed to detection (downscale-only cap)
    ocr_det_limit: int = 960  # detector long-side target; raise if tiny text is missed
    ocr_threads: int = 0  # onnxruntime intra-op threads; 0 = all CPU cores
    ocr_reuse_threshold: float = 0.9  # deprecated: ocr_text_diff (edit distance) replaces it
    translators: list[str] = field(default_factory=lambda: ["google"])
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = ""
    ollama_num_predict: int = 512
    deepl_api_key: str = ""
    openai_endpoint: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_model: str = ""
    libre_host: str = "http://127.0.0.1:5000"
    lingva_host: str = "https://lingva.ml"
    llm_system_prompt: str = ""  # optional custom LLM system prompt
    # Opt-in generic game/media context & glossary (never hardcoded to any title).
    game_context_enabled: bool = False
    game_context: str = ""
    glossary_text: str = ""  # lines of "source = target" or "source -> target"
    replace_rules_text: str = ""  # pre-translation lines of "find => replace"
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
    # TTS (Linux espeak/piper/spd-say)
    tts_enabled: bool = False
    tts_engine: str = "auto"
    tts_voice: str = ""
    tts_rate: int = 175
    tts_auto_read: bool = False
    tts_target: str = "translation"  # translation | source
    tts_duck_audio: bool = False
    tts_duck_volume: int = 30  # percentage (10..90) to lower other audio during TTS
    # AnkiConnect
    anki_host: str = "http://127.0.0.1:8765"
    anki_deck: str = "Default"
    # Network API
    network_enabled: bool = False
    network_port: int = 45727

    # Hotkeys
    global_hotkey: bool = False  # opt-in: portal GlobalShortcuts (shows a dialog once)
    hotkey_trigger: str = ""  # deprecated legacy alias; hotkey_capture is canonical
    # In-app shortcuts (QML Shortcut) and portal capture trigger. Empty disables the binding.
    hotkey_capture: str = "F8"
    hotkey_pause: str = "F9"
    hotkey_overlay: str = "F10"
    hotkey_region: str = "F7"
    hotkey_palette: str = "Ctrl+K"
    hotkey_minimize: str = "Ctrl+M"

    # Overlay (legacy keys kept for migration)
    overlay_opacity: float = 0.92
    overlay_font_pt: int = 14
    overlay_mode: str = "translation"  # translation | bilingual | source
    overlay_anchor: str = "above"  # above | below | top | bottom | manual | inplace
    overlay_inplace_bg: str = "auto"  # auto | solid | inpaint
    overlay_inplace_match_font: bool = True
    overlay_inplace_hide_on_capture: bool = True
    ocr_filter_hud_noise: bool = True
    overlay_offset_x: int = 0
    overlay_offset_y: int = -12
    overlay_max_width_pct: int = 60
    overlay_max_lines: int = 4
    overlay_plate_opacity: float = 0.72
    overlay_text_opacity: float = 1.0
    overlay_src_opacity: float = 0.85
    overlay_click_through: bool = True
    overlay_hide_on_blur: bool = True
    overlay_show_edges: bool = False
    overlay_monitor: str = "auto"
    overlay_fade_ms: int = 120
    overlay_auto_hide_s: float = 0.0  # 0 = sticky
    overlay_show_provider: bool = False
    overlay_text_color: str = ""  # empty = theme default
    overlay_plate_color: str = ""
    overlay_src_color: str = ""
    overlay_edge_color: str = ""
    overlay_font_family: str = ""  # empty = UI font
    overlay_font_weight: str = "medium"  # regular | medium | bold
    overlay_text_align: str = "left"  # left | center
    overlay_radius: int = 10
    overlay_pad_x: int = 14
    overlay_pad_y: int = 10
    overlay_line_height: float = 1.25
    overlay_show_region_edges: bool = False
    overlay_region_edge_color: str = "#cba6f7"
    overlay_region_edge_width: int = 2

    # Capture / UI
    capture_backend: str = "auto"  # auto | portal | grim | mss
    portal_pinned_only: bool = False  # when True + portal pinned, never fall back to desktop capture
    # OCR trigger (LunaTranslator parity): period = OCR every interval;
    # analysis = fast poll, OCR when the frame settled and changed vs the
    # last OCR; trigger = after a manual hotkey trigger, wait until the
    # frame stops changing, then OCR once. New installs default to analysis
    # because Linux/Wayland has no global mouse-click hook.
    ocr_auto_mode: str = "analysis"  # analysis | period | trigger
    fast_tick_ms: int = 200  # analysis/trigger settle poll cadence
    image_stability_threshold: float = 0.5  # analysis: settled vs previous frame (Luna 0.5)
    image_consistency_threshold: float = 0.95  # analysis: changed vs last OCR (Luna 0.95)
    ocr_trigger_delay_ms: int = 0  # trigger: wait before settle polling
    ocr_trigger_stable_similarity: float = 0.95  # trigger: settled similarity (Luna 0.95)
    ocr_text_diff: int = 3  # skip results within this edit distance (Luna)
    show_ocr_boxes: bool = True
    # Live translation card (in-app UI, global — not per-profile)
    live_translation_pt: int = 24
    live_src_pt: int = 15
    live_show_source: bool = True
    live_show_meta: bool = True
    live_show_preview: bool = True
    live_show_pipeline: bool = True
    history_limit: int = 200
    start_minimized: bool = False
    close_to_tray: bool = False  # opt-in: closing hides instead of quitting
    onboarding_done: bool = False
    theme: str = "graphite"  # graphite | mocha | macchiato | frappe | latte | system
    accent: str = "amber"
    active_profile: str = "default"
    profile_order: list[str] = field(default_factory=list)  # manual order; empty = creation order
    config_version: int = 2  # schema version for one-time default migrations
    # Input mode & text hooking
    input_mode: str = "ocr"  # ocr | hook | clipboard
    hook_backend: str = "auto"  # auto | lunahook | textractor | frida | ldpreload | cdp | procmem | websocket
    hook_flush_ms: int = 120
    hook_lunahook_dir: str = ""
    hook_textractor_dir: str = ""
    hook_ws_mode: str = "client"  # client | server
    hook_ws_url: str = "ws://127.0.0.1:6677"
    hook_auto_reselect: bool = True
    hook_skip_ocr_when_attached: bool = True

    # -- persistence -------------------------------------------------------
    @classmethod
    def load(cls) -> AppConfig:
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
        valid_fields = {f.name for f in fields(cls)}
        for k, v in data.items():
            if k not in valid_fields:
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
                    elif not isinstance(v, list):
                        continue
                    v = [str(x) for x in v]
                elif isinstance(default, str) and not isinstance(v, str):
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
        # Legacy provider names -> single "ollama".
        cfg.translators = _migrate_providers(cfg.translators)
        # The old shipped ollama default was milmmt-46-1b; new installs ship
        # no default (the user picks a discovered tag). Drop the stale one.
        if (cfg.ollama_model or "").strip() == "milmmt-46-1b":
            cfg.ollama_model = ""
        # Legacy OCR trigger ids -> Luna's canonical names.
        cfg.ocr_auto_mode = _canon_mode(cfg.ocr_auto_mode)
        # Legacy hotkey_trigger -> unified hotkey_capture when customized.
        raw_trigger = str(data.get("hotkey_trigger", "") or "").strip()
        raw_capture = data.get("hotkey_capture")
        if raw_trigger and raw_trigger != "F8" and raw_capture in (None, "", "F8"):
            cfg.hotkey_capture = raw_trigger
        # One-time v1 -> v2 migration for configs saved under older defaults:
        #   - overlay_show_provider defaulted to True and was frozen into disk
        #     on every save/exit even when the user never enabled it.
        #   - ocr_auto_mode defaulted to "trigger", which has no timer and
        #     translates only once on Start when global_hotkey is off.
        #   - pre-MSSIM byte-MAD thresholds (0.98/0.97) stall settling on video.
        try:
            file_ver = int(data.get("config_version", 1) or 1)
        except (TypeError, ValueError):
            file_ver = 1
        migrated = False
        if file_ver < 2:
            if data.get("overlay_show_provider") is True:
                cfg.overlay_show_provider = False
                migrated = True
            if cfg.ocr_auto_mode == "trigger" and not cfg.global_hotkey:
                cfg.ocr_auto_mode = "analysis"
                migrated = True
            if (cfg.image_stability_threshold >= 0.95
                    and cfg.image_consistency_threshold >= 0.97):
                cfg.image_stability_threshold = 0.5
                cfg.image_consistency_threshold = 0.95
                migrated = True
            cfg.config_version = 2
            migrated = True
        cfg._migrated = migrated  # type: ignore[attr-defined]
        # Decrypt API keys (plaintext values from older configs pass through).
        for name in _SECRET_FIELDS:
            setattr(cfg, name, _decrypt_secret(getattr(cfg, name, "")))
        return cfg

    def save(self) -> None:
        # Atomic + 0600: a crash mid-write can never corrupt the config,
        # and the API keys inside stay private to this user. Secret values
        # are encrypted before they reach the JSON file.
        data = asdict(self)
        for name in _SECRET_FIELDS:
            data[name] = _encrypt_secret(data.get(name, ""))
        atomic_write_json(config_dir() / "config.json", data)

    # -- effective per-profile values -------------------------------------
    def src_for(self, profile: Profile) -> str:
        return profile.src_lang or self.src_lang

    def resolve_src_lang(self, profile: Profile, text: str) -> tuple[str, str]:
        """Return (src_lang, detected_label).

        Explicit Auto (or global auto-detect) runs script/Latin detection.  If
        detection is uncertain and a concrete source language is configured,
        fall back to that language instead of guessing English.  When the
        user chose Auto and detection is uncertain, return "Auto" so
        providers with native language detection can handle the line.  An
        empty source setting only auto-detects when global auto-detect is on;
        with auto-detect off, empty means no source language is configured.
        """
        from .textutils import guess_source_lang
        setting = (self.src_for(profile) or "").strip()
        explicit_auto = setting.lower() == "auto"
        configured = "" if (explicit_auto or not setting) else setting
        auto = bool(self.auto_detect_lang) or explicit_auto
        if auto:
            # Kanji-only phrases (e.g. "証言") stay Japanese when Japanese is the
            # configured source language; otherwise CJK without kana is Chinese.
            default_cjk = ("Japanese" if configured.lower() == "japanese"
                           else "Chinese (Simplified)")
            try:
                g = guess_source_lang(text or "", default_cjk=default_cjk)
            except Exception:
                g = ""
            if g:
                return g, g
            if configured:
                return configured, ""
            return "Auto", ""
        return configured, ""

    def ocr_color_mode_for(self, profile: Profile) -> str:
        mode = (getattr(profile, "ocr_color_mode", "") or self.ocr_color_mode or "gray").strip().lower()
        return mode if mode in ("gray", "color", "bright") else "gray"

    def ocr_vertical_for(self, profile: Profile) -> bool:
        pv = getattr(profile, "ocr_vertical_text", None)
        return bool(self.ocr_vertical_text if pv is None else pv)

    def effective_game_context(self, profile: Profile) -> tuple[str, list[dict]]:
        """Return (context_text, glossary_entries) when game context is enabled."""
        pe = getattr(profile, "game_context_enabled", None)
        enabled = bool(self.game_context_enabled if pe is None else pe)
        if not enabled:
            return "", []
        ctx = (getattr(profile, "game_context", "") or "").strip() or (self.game_context or "").strip()
        glossary = parse_glossary(self.glossary_text) + parse_glossary(
            getattr(profile, "glossary_text", "") or "")
        return ctx, glossary

    def dst_for(self, profile: Profile) -> str:
        return profile.dst_lang or self.dst_lang

    def interval_for(self, profile: Profile) -> int:
        ms = int(profile.interval_ms or self.interval_ms)
        # Luna's execution period is 0.1..100 s; clamp hand-edited values
        # into that contract so a typo can never freeze or flood the loop.
        return max(100, min(100000, ms))

    def auto_mode_for(self, profile: Profile) -> str:
        mode = (profile.ocr_auto_mode or self.ocr_auto_mode
                or "analysis").strip().lower()
        mode = _MODE_ALIASES.get(mode, mode)
        return mode if mode in ("period", "analysis", "trigger") else "analysis"

    def fast_tick_for(self, profile: Profile) -> int:
        try:
            ms = int(profile.fast_tick_ms or self.fast_tick_ms)
        except (TypeError, ValueError):
            ms = 200
        return max(100, min(2000, ms))

    def stability_for(self, profile: Profile) -> float:
        return _clamp01(profile.image_stability_threshold
                        if profile.image_stability_threshold is not None
                        else self.image_stability_threshold, 0.5)

    def consistency_for(self, profile: Profile) -> float:
        return _clamp01(profile.image_consistency_threshold
                        if profile.image_consistency_threshold is not None
                        else self.image_consistency_threshold, 0.95)

    def text_diff_for(self, profile: Profile) -> int:
        """Luna's ocr_text_diff: skip results within this edit distance."""
        v = (profile.ocr_text_diff if profile.ocr_text_diff is not None
             else self.ocr_text_diff)
        try:
            return max(0, int(v))
        except (TypeError, ValueError):
            return 3

    def trigger_delay_for(self, profile: Profile) -> int:
        v = (profile.ocr_trigger_delay_ms
             if profile.ocr_trigger_delay_ms is not None
             else self.ocr_trigger_delay_ms)
        try:
            return max(0, min(10000, int(v or 0)))
        except (TypeError, ValueError):
            return 0

    def trigger_stable_for(self, profile: Profile) -> float:
        v = (profile.ocr_trigger_stable_similarity
             if profile.ocr_trigger_stable_similarity is not None
             else self.ocr_trigger_stable_similarity)
        return _clamp01(v, 0.95)

    def input_mode_for(self, profile: Profile) -> str:
        mode = (getattr(profile, "input_mode", "") or getattr(self, "input_mode", "ocr") or "ocr").strip().lower()
        return mode if mode in ("ocr", "hook", "clipboard") else "ocr"

    def hook_backend_for(self, profile: Profile) -> str:
        be = (getattr(profile, "hook_backend", "") or getattr(self, "hook_backend", "auto") or "auto").strip().lower()
        return be or "auto"

    def hook_flush_ms_for(self, profile: Profile) -> int:
        v = getattr(profile, "hook_flush_ms", None)
        if v is None:
            v = getattr(self, "hook_flush_ms", 120)
        try:
            return max(0, min(2000, int(v)))
        except (TypeError, ValueError):
            return 120

    @classmethod
    def from_dict(cls, data: dict) -> AppConfig:
        cfg = cls()
        valid_fields = {f.name for f in fields(cls)}
        for k, v in (data or {}).items():
            if k in valid_fields:
                setattr(cfg, k, v)
        cfg.ocr_auto_mode = _canon_mode(cfg.ocr_auto_mode)
        for name in _SECRET_FIELDS:
            setattr(cfg, name, _decrypt_secret(getattr(cfg, name, "")))
        return cfg


@dataclass
class Profile:
    name: str = "default"
    region: Region = field(default_factory=Region)
    # True when region coords are window-local (picked on a pinned portal
    # window frame); False when they are global screen coords (slurp).
    region_window_local: bool = False
    # Empty / zero means "inherit the global AppConfig value".
    src_lang: str = ""
    dst_lang: str = ""
    interval_ms: int = 0
    # OCR trigger overrides (""/None = inherit the global AppConfig value).
    ocr_auto_mode: str = ""
    fast_tick_ms: int = 0
    image_stability_threshold: float | None = None
    image_consistency_threshold: float | None = None
    ocr_trigger_delay_ms: int | None = None
    ocr_trigger_stable_similarity: float | None = None
    ocr_text_diff: int | None = None
    overlay_anchor: str = ""
    overlay_offset_x: int | None = None
    overlay_offset_y: int | None = None
    # Per-profile overlay overrides (None/"" = inherit global).
    overlay_mode: str = ""
    overlay_font_pt: int | None = None
    overlay_max_width_pct: int | None = None
    overlay_max_lines: int | None = None
    overlay_plate_opacity: float | None = None
    overlay_text_opacity: float | None = None
    overlay_src_opacity: float | None = None
    overlay_show_edges: bool | None = None
    overlay_show_provider: bool | None = None
    overlay_fade_ms: int | None = None
    overlay_auto_hide_s: float | None = None
    overlay_text_color: str = ""
    overlay_plate_color: str = ""
    overlay_src_color: str = ""
    overlay_edge_color: str = ""
    overlay_font_family: str = ""
    overlay_font_weight: str = ""
    overlay_text_align: str = ""
    overlay_radius: int | None = None
    overlay_pad_x: int | None = None
    overlay_pad_y: int | None = None
    overlay_line_height: float | None = None
    overlay_show_region_edges: bool | None = None
    overlay_region_edge_color: str = ""
    overlay_region_edge_width: int | None = None
    last_used: float = 0.0
    created_at: float = 0.0
    # Luna per-game parity: executable, free-form notes, hook codes (H/R/E),
    # per-game context/glossary overrides, and extra OCR regions.
    game_exe: str = ""
    game_notes: str = ""
    game_context_enabled: bool | None = None
    game_context: str = ""
    glossary_text: str = ""
    ocr_color_mode: str = ""
    ocr_vertical_text: bool | None = None
    hook_codes: list[str] = field(default_factory=list)
    extra_regions: list = field(default_factory=list)  # [{x,y,w,h}]
    input_mode: str = ""
    hook_backend: str = ""
    hook_flush_ms: int | None = None
    hook_selected_threads: list[str] = field(default_factory=list)
    wine_prefix: str = ""

    def path(self) -> Path:
        return _profile_path(self.name)

    def valid(self) -> bool:
        return self.region.valid()

    def all_regions(self) -> list[Region]:
        regs = [self.region]
        for r in self.extra_regions or []:
            try:
                regs.append(Region(x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                                   w=int(r.get("w", 0)), h=int(r.get("h", 0))))
            except Exception:
                continue
        return [r for r in regs if r.valid()]

    def save(self) -> None:
        profiles_dir().mkdir(parents=True, exist_ok=True)
        if not self.created_at:
            self.created_at = time.time()
        data = {
            "name": self.name,
            "region": asdict(self.region),
            "region_window_local": bool(self.region_window_local),
            "src_lang": self.src_lang,
            "dst_lang": self.dst_lang,
            "interval_ms": self.interval_ms,
            "ocr_auto_mode": _canon_mode(self.ocr_auto_mode),
            "fast_tick_ms": self.fast_tick_ms,
            "image_stability_threshold": self.image_stability_threshold,
            "image_consistency_threshold": self.image_consistency_threshold,
            "ocr_trigger_delay_ms": self.ocr_trigger_delay_ms,
            "ocr_trigger_stable_similarity": self.ocr_trigger_stable_similarity,
            "ocr_text_diff": self.ocr_text_diff,
            "overlay_anchor": self.overlay_anchor,
            "overlay_offset_x": self.overlay_offset_x,
            "overlay_offset_y": self.overlay_offset_y,
            "overlay_mode": self.overlay_mode,
            "overlay_font_pt": self.overlay_font_pt,
            "overlay_max_width_pct": self.overlay_max_width_pct,
            "overlay_max_lines": self.overlay_max_lines,
            "overlay_plate_opacity": self.overlay_plate_opacity,
            "overlay_text_opacity": self.overlay_text_opacity,
            "overlay_src_opacity": self.overlay_src_opacity,
            "overlay_show_edges": self.overlay_show_edges,
            "overlay_show_provider": self.overlay_show_provider,
            "overlay_fade_ms": self.overlay_fade_ms,
            "overlay_auto_hide_s": self.overlay_auto_hide_s,
            "overlay_text_color": self.overlay_text_color,
            "overlay_plate_color": self.overlay_plate_color,
            "overlay_src_color": self.overlay_src_color,
            "overlay_edge_color": self.overlay_edge_color,
            "overlay_font_family": self.overlay_font_family,
            "overlay_font_weight": self.overlay_font_weight,
            "overlay_text_align": self.overlay_text_align,
            "overlay_radius": self.overlay_radius,
            "overlay_pad_x": self.overlay_pad_x,
            "overlay_pad_y": self.overlay_pad_y,
            "overlay_line_height": self.overlay_line_height,
            "overlay_show_region_edges": self.overlay_show_region_edges,
            "overlay_region_edge_color": self.overlay_region_edge_color,
            "overlay_region_edge_width": self.overlay_region_edge_width,
            "last_used": self.last_used,
            "created_at": self.created_at,
            "game_exe": self.game_exe,
            "game_notes": self.game_notes,
            "game_context_enabled": self.game_context_enabled,
            "game_context": self.game_context,
            "glossary_text": self.glossary_text,
            "ocr_color_mode": self.ocr_color_mode,
            "ocr_vertical_text": self.ocr_vertical_text,
            "hook_codes": list(self.hook_codes or []),
            "extra_regions": [dict(r) for r in (self.extra_regions or [])],
            "input_mode": self.input_mode,
            "hook_backend": self.hook_backend,
            "hook_flush_ms": self.hook_flush_ms,
            "hook_selected_threads": list(self.hook_selected_threads or []),
            "wine_prefix": self.wine_prefix,
        }
        # Atomic + 0600 write: a crash mid-save can never truncate a
        # profile, which would silently reset its region on next load.
        atomic_write_json(self.path(), data)

    @classmethod
    def _parse_extra(cls, data: dict) -> list:
        out = []
        for r in (data.get("extra_regions") or []):
            try:
                if isinstance(r, dict):
                    out.append({"x": int(r.get("x", 0)), "y": int(r.get("y", 0)),
                                "w": int(r.get("w", 0)), "h": int(r.get("h", 0))})
            except Exception:
                continue
        return out

    @classmethod
    def _parse_str_list(cls, data: dict, key: str, limit: int = 32) -> list[str]:
        items = data.get(key) or []
        return [str(h) for h in items if str(h).strip()][:limit]

    @classmethod
    def _parse_hooks(cls, data: dict) -> list[str]:
        return cls._parse_str_list(data, "hook_codes", limit=32)

    @classmethod
    def load(cls, name: str) -> Profile:
        safe_name = _safe_profile_name(name)
        p = _profile_path(safe_name)
        if not p.exists():
            return cls(name=safe_name)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return cls(name=safe_name)
        if not isinstance(data, dict):
            return cls(name=safe_name)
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
        try:
            created_at = float(data.get("created_at", 0.0) or 0.0)
        except (TypeError, ValueError):
            created_at = 0.0
        if not created_at:
            try:
                created_at = float(p.stat().st_mtime)
            except Exception:
                created_at = 0.0
        return cls(
            name=str(data.get("name", name) or name),
            region=region,
            region_window_local=bool(data.get("region_window_local", False)),
            src_lang=str(data.get("src_lang", "") or ""),
            dst_lang=str(data.get("dst_lang", "") or ""),
            interval_ms=interval,
            ocr_auto_mode=_canon_mode(str(data.get("ocr_auto_mode", "") or "")),
            fast_tick_ms=_opt_int(data.get("fast_tick_ms")) or 0,
            image_stability_threshold=_opt_float(data.get("image_stability_threshold")),
            image_consistency_threshold=_opt_float(data.get("image_consistency_threshold")),
            ocr_trigger_delay_ms=_opt_int(data.get("ocr_trigger_delay_ms")),
            ocr_trigger_stable_similarity=_opt_float(data.get("ocr_trigger_stable_similarity")),
            ocr_text_diff=_opt_int(data.get("ocr_text_diff")),
            overlay_anchor=str(data.get("overlay_anchor", "") or ""),
            overlay_offset_x=_opt_int(data.get("overlay_offset_x")),
            overlay_offset_y=_opt_int(data.get("overlay_offset_y")),
            overlay_mode=str(data.get("overlay_mode", "") or ""),
            overlay_font_pt=_opt_int(data.get("overlay_font_pt")),
            overlay_max_width_pct=_opt_int(data.get("overlay_max_width_pct")),
            overlay_max_lines=_opt_int(data.get("overlay_max_lines")),
            overlay_plate_opacity=_opt_float(data.get("overlay_plate_opacity")),
            overlay_text_opacity=_opt_float(data.get("overlay_text_opacity")),
            overlay_src_opacity=_opt_float(data.get("overlay_src_opacity")),
            overlay_show_edges=_opt_bool(data.get("overlay_show_edges")),
            overlay_show_provider=_opt_bool(data.get("overlay_show_provider")),
            overlay_fade_ms=_opt_int(data.get("overlay_fade_ms")),
            overlay_auto_hide_s=_opt_float(data.get("overlay_auto_hide_s")),
            overlay_text_color=str(data.get("overlay_text_color", "") or ""),
            overlay_plate_color=str(data.get("overlay_plate_color", "") or ""),
            overlay_src_color=str(data.get("overlay_src_color", "") or ""),
            overlay_edge_color=str(data.get("overlay_edge_color", "") or ""),
            overlay_font_family=str(data.get("overlay_font_family", "") or ""),
            overlay_font_weight=str(data.get("overlay_font_weight", "") or ""),
            overlay_text_align=str(data.get("overlay_text_align", "") or ""),
            overlay_radius=_opt_int(data.get("overlay_radius")),
            overlay_pad_x=_opt_int(data.get("overlay_pad_x")),
            overlay_pad_y=_opt_int(data.get("overlay_pad_y")),
            overlay_line_height=_opt_float(data.get("overlay_line_height")),
            overlay_show_region_edges=_opt_bool(data.get("overlay_show_region_edges")),
            overlay_region_edge_color=str(data.get("overlay_region_edge_color", "") or ""),
            overlay_region_edge_width=_opt_int(data.get("overlay_region_edge_width")),
            last_used=_opt_float(data.get("last_used")) or 0.0,
            created_at=float(created_at or 0.0),
            game_exe=str(data.get("game_exe", "") or ""),
            game_notes=str(data.get("game_notes", "") or ""),
            game_context_enabled=_opt_bool(data.get("game_context_enabled")),
            game_context=str(data.get("game_context", "") or ""),
            glossary_text=str(data.get("glossary_text", "") or ""),
            ocr_color_mode=str(data.get("ocr_color_mode", "") or ""),
            ocr_vertical_text=_opt_bool(data.get("ocr_vertical_text")),
            hook_codes=cls._parse_hooks(data),
            extra_regions=cls._parse_extra(data),
            input_mode=str(data.get("input_mode", "") or ""),
            hook_backend=str(data.get("hook_backend", "") or ""),
            hook_flush_ms=_opt_int(data.get("hook_flush_ms")),
            hook_selected_threads=cls._parse_str_list(data, "hook_selected_threads", limit=32),
            wine_prefix=str(data.get("wine_prefix", "") or ""),
        )

    @classmethod
    def from_dict(cls, data: dict) -> Profile:
        data = data or {}
        r = data.get("region", {}) or {}
        return cls(
            name=str(data.get("name", "default") or "default"),
            region=Region(
                x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                w=int(r.get("w", 800)), h=int(r.get("h", 200))),
            region_window_local=bool((data or {}).get("region_window_local", False)),
            src_lang=str(data.get("src_lang", "") or ""),
            dst_lang=str(data.get("dst_lang", "") or ""),
            interval_ms=int(data.get("interval_ms", 0) or 0),
            ocr_auto_mode=_canon_mode(str(data.get("ocr_auto_mode", "") or "")),
            fast_tick_ms=_opt_int(data.get("fast_tick_ms")) or 0,
            image_stability_threshold=_opt_float(data.get("image_stability_threshold")),
            image_consistency_threshold=_opt_float(data.get("image_consistency_threshold")),
            ocr_trigger_delay_ms=_opt_int(data.get("ocr_trigger_delay_ms")),
            ocr_trigger_stable_similarity=_opt_float(data.get("ocr_trigger_stable_similarity")),
            ocr_text_diff=_opt_int(data.get("ocr_text_diff")),
            overlay_anchor=str(data.get("overlay_anchor", "") or ""),
            overlay_offset_x=_opt_int(data.get("overlay_offset_x")),
            overlay_offset_y=_opt_int(data.get("overlay_offset_y")),
            overlay_mode=str(data.get("overlay_mode", "") or ""),
            overlay_font_pt=_opt_int(data.get("overlay_font_pt")),
            overlay_max_width_pct=_opt_int(data.get("overlay_max_width_pct")),
            overlay_max_lines=_opt_int(data.get("overlay_max_lines")),
            overlay_plate_opacity=_opt_float(data.get("overlay_plate_opacity")),
            overlay_text_opacity=_opt_float(data.get("overlay_text_opacity")),
            overlay_src_opacity=_opt_float(data.get("overlay_src_opacity")),
            overlay_show_edges=_opt_bool(data.get("overlay_show_edges")),
            overlay_show_provider=_opt_bool(data.get("overlay_show_provider")),
            overlay_fade_ms=_opt_int(data.get("overlay_fade_ms")),
            overlay_auto_hide_s=_opt_float(data.get("overlay_auto_hide_s")),
            overlay_text_color=str(data.get("overlay_text_color", "") or ""),
            overlay_plate_color=str(data.get("overlay_plate_color", "") or ""),
            overlay_src_color=str(data.get("overlay_src_color", "") or ""),
            overlay_edge_color=str(data.get("overlay_edge_color", "") or ""),
            overlay_font_family=str(data.get("overlay_font_family", "") or ""),
            overlay_font_weight=str(data.get("overlay_font_weight", "") or ""),
            overlay_text_align=str(data.get("overlay_text_align", "") or ""),
            overlay_radius=_opt_int(data.get("overlay_radius")),
            overlay_pad_x=_opt_int(data.get("overlay_pad_x")),
            overlay_pad_y=_opt_int(data.get("overlay_pad_y")),
            overlay_line_height=_opt_float(data.get("overlay_line_height")),
            overlay_show_region_edges=_opt_bool(data.get("overlay_show_region_edges")),
            overlay_region_edge_color=str(data.get("overlay_region_edge_color", "") or ""),
            overlay_region_edge_width=_opt_int(data.get("overlay_region_edge_width")),
            last_used=_opt_float(data.get("last_used")) or 0.0,
            created_at=float(data.get("created_at", 0.0) or 0.0),
            game_exe=str(data.get("game_exe", "") or ""),
            game_notes=str(data.get("game_notes", "") or ""),
            game_context_enabled=_opt_bool(data.get("game_context_enabled")),
            game_context=str(data.get("game_context", "") or ""),
            glossary_text=str(data.get("glossary_text", "") or ""),
            ocr_color_mode=str(data.get("ocr_color_mode", "") or ""),
            ocr_vertical_text=_opt_bool(data.get("ocr_vertical_text")),
            hook_codes=cls._parse_hooks(data or {}),
            extra_regions=cls._parse_extra(data or {}),
            input_mode=str((data or {}).get("input_mode", "") or ""),
            hook_backend=str((data or {}).get("hook_backend", "") or ""),
            hook_flush_ms=_opt_int((data or {}).get("hook_flush_ms")),
            hook_selected_threads=cls._parse_str_list(data or {}, "hook_selected_threads", limit=32),
            wine_prefix=str((data or {}).get("wine_prefix", "") or ""),
        )

    @classmethod
    def list_names(cls) -> list[str]:
        d = profiles_dir()
        if not d.exists():
            return ["default"]
        names = sorted(p.stem for p in d.glob("*.json"))
        return names or ["default"]


def _opt_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _opt_float(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _opt_bool(value) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    s = str(value).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return None


def parse_glossary(text: str | None) -> list[dict]:
    """Parse newline-separated 'source = target' / 'source -> target' lines."""
    out: list[dict] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        sep = next((s for s in ("->", "=>", "=", "\t") if s in line), None)
        if sep is None:
            continue
        left, right = line.split(sep, 1)
        src, dst = left.strip(), right.strip()
        if src and dst:
            out.append({"src": src, "dst": dst})
    return out


def parse_replace_rules(text: str | None) -> list:
    """Parse newline-separated 'find => replace' rules (prefix 're:' for regex)."""
    from .textprocess import ReplaceRule
    rules: list[ReplaceRule] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        sep = next((s for s in ("=>", "->", "=", "\t") if s in line), None)
        if sep is None:
            continue
        left, right = line.split(sep, 1)
        pattern = left.strip()
        replacement = right.strip()
        if not pattern:
            continue
        is_regex = False
        if pattern.startswith("re:"):
            is_regex = True
            pattern = pattern[3:].strip()
        if pattern:
            rules.append(ReplaceRule(pattern=pattern, replacement=replacement, regex=is_regex))
    return rules


def _migrate_providers(names: list[str]) -> list[str]:
    """Collapse legacy ollama names to the single "ollama" provider."""
    out: list[str] = []
    for n in names or []:
        nl = str(n).strip().lower()
        if nl in ("ollama-milmmt", "milmmt", "ollama-generic") or nl.startswith("ollama:"):
            nl = "ollama"
        else:
            nl = str(n).strip()
        if nl and nl not in out:
            out.append(nl)
    return out or ["google"]
