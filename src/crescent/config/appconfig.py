"""Application-wide configuration dataclass and persistence."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields

from ..atomicio import atomic_write_json
from ..i18n import normalize_locale_preference
from .coercion import (
    _INVALID_CONFIG_VALUE,
    _MODE_ALIASES,
    _canon_mode,
    _clamp01,
    _coerce_config_value,
    _normalize_anki_config,
    parse_glossary,
)
from .paths import _resolve_config_dir
from .profile import Profile
from .providers import (
    ProviderConfig,
    _flat_provider_snapshot,
    _json_safe,
    _migrate_providers,
    _normalize_enabled_plugin_ids,
    _project_flat_from_providers,
    _reconcile_providers_with_flat,
    normalize_provider_instances,
    providers_from_legacy,
)
from .secrets import (
    _SECRET_FIELDS,
    _decrypt_provider_payload,
    _encrypt_provider_payload,
    _resolve_decrypt_secret,
    _resolve_encrypt_secret,
)


@dataclass
class AppConfig:
    # Translation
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
    ocrspace_api_key: str = field(default="", repr=False)
    gvision_api_key: str = field(default="", repr=False)
    ocr_rec_model: str = ""  # auto by src lang | v5 | v5-server | v6-small | v6-medium | english | korean | bundled | custom .onnx path
    ocr_max_side: int = 1280  # longest side handed to detection
    ocr_det_limit: int = 960  # detector long-side target; raise if tiny text is missed
    ocr_threads: int = 0  # onnxruntime intra-op threads; 0 = all CPU cores
    ocr_reuse_threshold: float = 0.9  # deprecated: ocr_text_diff replaces it
    # Legacy projection of enabled provider instance names/order. Kept in
    # sync with `providers` for existing UI/API consumers.
    translators: list[str] = field(default_factory=lambda: ["google"])
    # Named, ordered provider instances. Empty in direct
    # construction triggers migration from the legacy flat fields above.
    providers: list[ProviderConfig] = field(default_factory=list)
    # Task 3.4: opt-in plugin ids. Empty means no plugin module is ever
    # imported/executed; plugins are disabled by default.
    enabled_plugins: list[str] = field(default_factory=list)
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = ""
    ollama_num_predict: int = 512
    llamacpp_managed: bool = True
    llamacpp_binary: str = ""
    llamacpp_host: str = "http://127.0.0.1:8080"
    llamacpp_model_path: str = ""
    llamacpp_model: str = ""
    llamacpp_gpu_layers: int = -1
    llamacpp_ctx_size: int = 4096
    llamacpp_threads: int = 0
    deepl_api_key: str = field(default="", repr=False)
    openai_endpoint: str = "https://api.openai.com/v1"
    openai_api_key: str = field(default="", repr=False)
    openai_model: str = ""
    libre_host: str = "http://127.0.0.1:5000"
    lingva_host: str = "https://lingva.ml"
    llm_system_prompt: str = ""  # optional custom LLM system prompt
    # Opt-in generic game/media context & glossary.
    game_context_enabled: bool = False
    game_context: str = ""
    glossary_text: str = ""  # lines of "source = target" or "source -> target"
    replace_rules_text: str = ""  # pre-translation lines of "find => replace"
    use_trans_cache: bool = True
    translation_memory_path: str = ""  # empty = XDG config translation_memory.json
    request_interval: float = 0.0
    context_lines: int = 5
    # Text processing
    tp_remove_controls: bool = True
    tp_normalize_unicode: bool = True
    tp_strip_html: bool = True
    tp_strip_braces: bool = True
    tp_collapse_newlines: bool = True
    tp_dedup: bool = True
    clipboard_auto_output: str = "off"  # off | translation | original | both
    history_autosave: bool = True
    # TTS
    tts_enabled: bool = False
    tts_engine: str = "auto"
    tts_voice: str = ""
    tts_rate: int = 175
    tts_auto_read: bool = False
    tts_target: str = "translation"  # translation | source
    tts_duck_audio: bool = False
    tts_duck_volume: int = 30  # percentage to lower other audio during TTS
    # AnkiConnect
    anki_host: str = "http://127.0.0.1:8765"
    anki_deck: str = "Default"
    anki_model: str = "Basic"
    anki_front_field: str = "Front"
    anki_back_field: str = "Back"
    anki_tags: list[str] = field(default_factory=lambda: ["crescent"])
    anki_context_enabled: bool = False
    anki_context_field: str = "Context"
    anki_context_content: str = "both"  # both | context | sentence
    anki_duplicate_policy: str = "prevent"  # prevent | allow
    # Dictionary
    dict_source: str = "auto"  # auto | offline | jmdict | yomitan | jisho
    dict_jmdict_path: str = ""  # optional local EDICT/JMdict file or data dir
    dict_online_fallback: bool = True
    dict_tokenizer: bool = True
    # Network API
    network_enabled: bool = False
    network_port: int = 45727

    # Hotkeys
    global_hotkey: bool = False  # opt-in: portal GlobalShortcuts
    hotkey_trigger: str = ""  # deprecated legacy alias; hotkey_capture is canonical
    # In-app shortcuts and portal capture trigger. Empty disables the binding.
    hotkey_capture: str = "F8"
    hotkey_pause: str = "F9"
    hotkey_overlay: str = "F10"
    hotkey_region: str = "F7"
    hotkey_palette: str = "Ctrl+K"
    hotkey_minimize: str = "Ctrl+M"

    # Overlay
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
    # OCR trigger: period = OCR every interval;
    # analysis = fast poll, OCR when the frame settled and changed vs the
    # last OCR; trigger = after a manual hotkey trigger, wait until the
    # frame stops changing, then OCR once. New installs default to analysis
    # because Linux/Wayland has no global mouse-click hook.
    ocr_auto_mode: str = "analysis"  # analysis | period | trigger
    fast_tick_ms: int = 200  # analysis/trigger settle poll cadence
    image_stability_threshold: float = 0.5  # analysis: settled vs previous frame
    image_consistency_threshold: float = 0.95  # analysis: changed vs last OCR
    ocr_trigger_delay_ms: int = 0  # trigger: wait before settle polling
    ocr_trigger_stable_similarity: float = 0.95  # trigger: settled similarity
    ocr_text_diff: int = 3  # skip results within this edit distance
    show_ocr_boxes: bool = True
    # Live translation card
    live_translation_pt: int = 24
    live_src_pt: int = 15
    live_show_source: bool = True
    live_show_meta: bool = True
    live_show_preview: bool = True
    live_show_pipeline: bool = True
    # Floating reader (LunaTranslator-style compact default window)
    ui_start_compact: bool = True
    reader_opacity: float = 0.88
    reader_bg_transparent: bool = False
    reader_toolbar_locked: bool = False
    reader_always_on_top: bool = True
    reader_toolbar_actions: list[str] = field(default_factory=lambda: [
        "toggle_run",
        "capture_once",
        "pick_region",
        "input_mode",
        "hook_threads",
        "quick_translate",
        "toggle_source",
        "toggle_overlay",
        "opacity",
        "lock_toolbar",
        "history",
        "settings",
        "expand",
        "minimize",
    ])
    history_limit: int = 200
    start_minimized: bool = False
    close_to_tray: bool = False  # opt-in: closing hides instead of quitting
    # Legacy setup-checklist dismissal flag, kept for old configs and tests.
    onboarding_done: bool = False
    # Guided first-run setup wizard state.
    onboarding_step: int = 0
    onboarding_completed: bool = False
    onboarding_skipped: bool = False
    onboarding_wizard_version: int = 1
    theme: str = "graphite"  # graphite | mocha | macchiato | frappe | latte | system
    accent: str = "amber"
    locale: str = "system"  # system | en | tr
    reduce_motion: bool = False  # disable UI transitions/animations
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
    # Watch running processes and auto-switch to a profile whose game_exe
    # matches; users can opt out from Profiles > Game & Hooks.
    profile_auto_switch: bool = True

    def __post_init__(self) -> None:
        _normalize_anki_config(self)
        self.locale = normalize_locale_preference(getattr(self, "locale", "system"))
        self._provider_diagnostics = list(
            getattr(self, "_provider_diagnostics", []) or [])
        self.enabled_plugins = _normalize_enabled_plugin_ids(
            getattr(self, "enabled_plugins", []))
        raw_providers = getattr(self, "providers", None)
        warnings: list[str] = []
        if raw_providers is None:
            warnings.append(
                "providers: null value; falling back to legacy flat provider settings")
        if raw_providers:
            providers = normalize_provider_instances(raw_providers, warnings=warnings)
            if not providers:
                warnings.append(
                    "providers: no valid provider instances found; "
                    "falling back to legacy flat provider settings")
                raw_providers = None
            else:
                self.providers = providers
                self._provider_diagnostics.extend(warnings)
                _project_flat_from_providers(self, providers)
        if not raw_providers:
            raw_names = list(self.translators or [])
            providers = providers_from_legacy(raw_names, self, warnings=warnings)
            self.providers = providers
            self._provider_diagnostics.extend(warnings)
            self.translators = [p.name for p in providers if p.enabled]
        self._legacy_snapshot = _flat_provider_snapshot(self)

    @property
    def provider_diagnostics(self) -> list[str]:
        """Migration/fallback notices surfaced in Diagnostics/status reports."""
        return list(getattr(self, "_provider_diagnostics", []) or [])

    @property
    def provider_warnings(self) -> list[str]:
        return self.provider_diagnostics

    @property
    def migration_warnings(self) -> list[str]:
        return self.provider_diagnostics

    def get_provider_instance(self, name: str) -> ProviderConfig | None:
        wanted = str(name or "").strip()
        if not wanted:
            return None
        for p in self.effective_providers():
            if p.name == wanted:
                return p
        low = wanted.lower()
        for p in self.effective_providers():
            if p.name.lower() == low:
                return p
        return None

    def effective_providers(self) -> list[ProviderConfig]:
        """Provider instances including any unsaved legacy flat edits."""
        providers = normalize_provider_instances(
            getattr(self, "providers", None) or [], warnings=[])
        if not providers:
            return []
        old = getattr(self, "_legacy_snapshot", None)
        if old is not None:
            current = _flat_provider_snapshot(self)
            if current != old:
                reconciled = _reconcile_providers_with_flat(
                    providers, old, current, warnings=[])
                providers = normalize_provider_instances(
                    reconciled, warnings=[])
        return providers

    def sync_providers(self) -> list[ProviderConfig]:
        """Reconcile legacy flat edits and provider instances in place."""
        old = getattr(self, "_legacy_snapshot", None)
        current = _flat_provider_snapshot(self)
        warnings: list[str] = []
        providers = normalize_provider_instances(
            getattr(self, "providers", None) or [], warnings=warnings)
        if old is not None and current != old:
            providers = _reconcile_providers_with_flat(
                providers, old, current, warnings=warnings)
            providers = normalize_provider_instances(providers, warnings=warnings)
            self.providers = providers
            self.translators = [p.name for p in providers if p.enabled]
        else:
            self.providers = providers
            _project_flat_from_providers(self, providers)
        diags = list(getattr(self, "_provider_diagnostics", []) or [])
        for item in warnings:
            if item not in diags:
                diags.append(item)
        self._provider_diagnostics = diags
        self._legacy_snapshot = _flat_provider_snapshot(self)
        return self.providers

    # -- persistence -------------------------------------------------------
    @classmethod
    def load(cls) -> AppConfig:
        p = _resolve_config_dir() / "config.json"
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
        warnings: list[str] = []
        for key in sorted(set(data) - valid_fields):
            warnings.append(
                f"unknown config field {key!r} ignored (legacy compatibility)")
        for k, v in data.items():
            if k not in valid_fields:
                continue
            if k == "providers":
                continue
            default = getattr(cfg, k)
            coerced = _coerce_config_value(default, v)
            if coerced is _INVALID_CONFIG_VALUE:
                continue
            setattr(cfg, k, coerced)
        cfg.enabled_plugins = _normalize_enabled_plugin_ids(
            getattr(cfg, "enabled_plugins", []))
        # Legacy overlay opacity -> plate opacity.
        if "overlay_plate_opacity" not in data and "overlay_opacity" in data:
            try:
                cfg.overlay_plate_opacity = float(data["overlay_opacity"])
            except (TypeError, ValueError):
                pass
        # Legacy provider names -> single "ollama".
        raw_translators = list(cfg.translators or [])
        cfg.translators = _migrate_providers(raw_translators)
        # The old shipped ollama default was milmmt-46-1b; new installs ship
        # no default. Drop the stale one.
        if (cfg.ollama_model or "").strip() == "milmmt-46-1b":
            cfg.ollama_model = ""
        # Legacy OCR trigger ids -> Luna's canonical names.
        cfg.ocr_auto_mode = _canon_mode(cfg.ocr_auto_mode)
        _normalize_anki_config(cfg)
        try:
            cfg.onboarding_step = max(0, min(4, int(cfg.onboarding_step)))
        except (TypeError, ValueError):
            cfg.onboarding_step = 0
        cfg.locale = normalize_locale_preference(getattr(cfg, "locale", "system"))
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
        # - pre-MSSIM byte-MAD thresholds stall settling on video.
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
        # Pre-wizard configs on disk belong to existing installs. They must
        # not be forced through the new setup wizard on upgrade, regardless
        # of whether the old dismissible banner was ever dismissed.
        if "onboarding_wizard_version" not in data:
            cfg.onboarding_completed = True
            cfg.onboarding_skipped = False
            cfg.onboarding_wizard_version = 1
            migrated = True
        # Decrypt API keys.
        for name in _SECRET_FIELDS:
            setattr(cfg, name, _resolve_decrypt_secret(getattr(cfg, name, "")))

        raw_providers_present = "providers" in data
        raw_providers = data.get("providers") if raw_providers_present else None
        used_provider_list = False
        if raw_providers_present and raw_providers is None:
            warnings.append(
                "providers: null value; falling back to legacy flat provider settings")
        elif raw_providers is not None:
            if not isinstance(raw_providers, list):
                warnings.append(
                    "providers: invalid value, expected a list; falling back to legacy flat provider settings")
            else:
                decrypted = []
                for item in raw_providers:
                    if isinstance(item, dict):
                        decrypted.append(_decrypt_provider_payload(item))
                    else:
                        decrypted.append(item)
                providers = normalize_provider_instances(decrypted, warnings=warnings)
                if raw_providers and not providers:
                    warnings.append(
                        "providers: no valid provider instances found; "
                        "falling back to legacy flat provider settings")
                else:
                    cfg.providers = providers
                    _project_flat_from_providers(cfg, providers)
                    used_provider_list = True
        if not used_provider_list:
            providers = providers_from_legacy(
                raw_translators, cfg, warnings=warnings)
            cfg.providers = providers
            cfg.translators = [p.name for p in providers if p.enabled]
            # Persist the one-time legacy-flat -> provider-instance schema
            # migration on next controller startup, like the v1->v2 pass.
            migrated = True
        cfg._migrated = migrated  # type: ignore[attr-defined]
        cfg._provider_diagnostics = warnings
        cfg._legacy_snapshot = _flat_provider_snapshot(cfg)
        return cfg

    def save(self) -> None:
        # Atomic + 0600: a crash mid-write can never corrupt the config,
        # and the API keys inside stay private to this user. Secret values
        # are
        # encrypted before they reach the JSON file.
        self.sync_providers()
        data = asdict(self)
        for name in _SECRET_FIELDS:
            data[name] = _resolve_encrypt_secret(data.get(name, ""))
        providers_payload = []
        for provider in data.get("providers") or []:
            if isinstance(provider, dict):
                providers_payload.append(
                    _encrypt_provider_payload(_json_safe(provider)))
        data["providers"] = providers_payload
        atomic_write_json(_resolve_config_dir() / "config.json", data)

    # -- effective per-profile values -------------------------------------
    def src_for(self, profile: Profile) -> str:
        return profile.src_lang or self.src_lang

    def resolve_src_lang(self, profile: Profile, text: str) -> tuple[str, str]:
        """Return.

        Explicit Auto runs script/Latin detection. If
        detection is uncertain and a concrete source language is configured,
        fall back to that language instead of guessing English.  When the
        user chose Auto and detection is uncertain, return "Auto" so
        providers with native language detection can handle the line.  An
        empty source setting only auto-detects when global auto-detect is on;
        with auto-detect off, empty means no source language is configured.
        """
        from ..textutils import guess_source_lang
        setting = (self.src_for(profile) or "").strip()
        explicit_auto = setting.lower() == "auto"
        configured = "" if (explicit_auto or not setting) else setting
        auto = bool(self.auto_detect_lang) or explicit_auto
        if auto:
            # Kanji-only phrases stay Japanese when Japanese is the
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
        """Return when game context is enabled."""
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
        data = data if isinstance(data, dict) else {}
        valid_fields = {f.name for f in fields(cls)}
        warnings: list[str] = []
        for key in sorted(set(data) - valid_fields):
            warnings.append(
                f"unknown config field {key!r} ignored (legacy compatibility)")
        for k, v in data.items():
            if k not in valid_fields or k == "providers":
                continue
            default = getattr(cfg, k)
            coerced = _coerce_config_value(default, v)
            if coerced is _INVALID_CONFIG_VALUE:
                continue
            setattr(cfg, k, coerced)
        if isinstance(cfg.translators, str):
            cfg.translators = [
                s.strip() for s in cfg.translators.split(",") if s.strip()]
        elif not isinstance(cfg.translators, (list, tuple)):
            cfg.translators = ["google"]
        cfg.translators = [str(x) for x in cfg.translators]
        cfg.enabled_plugins = _normalize_enabled_plugin_ids(
            getattr(cfg, "enabled_plugins", []))
        cfg.ocr_auto_mode = _canon_mode(cfg.ocr_auto_mode)
        _normalize_anki_config(cfg)
        try:
            cfg.onboarding_step = max(0, min(4, int(cfg.onboarding_step)))
        except (TypeError, ValueError):
            cfg.onboarding_step = 0
        if data and "onboarding_wizard_version" not in data:
            # Legacy serialized config: existing install, do not force wizard.
            cfg.onboarding_completed = True
            cfg.onboarding_skipped = False
            cfg.onboarding_wizard_version = 1
        for name in _SECRET_FIELDS:
            setattr(cfg, name, _resolve_decrypt_secret(getattr(cfg, name, "")))

        raw_translators = list(cfg.translators or [])
        raw_providers_present = "providers" in data
        raw_providers = data.get("providers") if raw_providers_present else None
        used_provider_list = False
        if raw_providers_present and raw_providers is None:
            warnings.append(
                "providers: null value; falling back to legacy flat provider settings")
        elif raw_providers is not None:
            if not isinstance(raw_providers, list):
                warnings.append(
                    "providers: invalid value, expected a list; falling back to legacy flat provider settings")
            else:
                decrypted = []
                for item in raw_providers:
                    if isinstance(item, dict):
                        decrypted.append(_decrypt_provider_payload(item))
                    elif isinstance(item, ProviderConfig):
                        decrypted.append(item)
                    else:
                        decrypted.append(item)
                providers = normalize_provider_instances(decrypted, warnings=warnings)
                if raw_providers and not providers:
                    warnings.append(
                        "providers: no valid provider instances found; "
                        "falling back to legacy flat provider settings")
                else:
                    cfg.providers = providers
                    _project_flat_from_providers(cfg, providers)
                    used_provider_list = True
        if not used_provider_list:
            providers = providers_from_legacy(
                raw_translators, cfg, warnings=warnings)
            cfg.providers = providers
            cfg.translators = [p.name for p in providers if p.enabled]
        cfg.locale = normalize_locale_preference(getattr(cfg, "locale", "system"))
        cfg._provider_diagnostics = warnings
        cfg._legacy_snapshot = _flat_provider_snapshot(cfg)
        return cfg
