"""Per-game profile dataclass and profile JSON IO."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..atomicio import atomic_write_json
from .coercion import _bool_or, _canon_mode, _opt_bool, _opt_float, _opt_int
from .paths import (
    _profile_candidate_path,
    _profile_name_is_path_safe,
    _profile_path,
    _resolve_profiles_dir,
    _safe_profile_name,
    profile_name_is_valid,
)
from .region import Region


@dataclass
class Profile:
    name: str = "default"
    region: Region = field(default_factory=Region)
    # True when region coords are window-local (picked on a pinned portal
    # window frame); False when they are global screen coords.
    region_window_local: bool = False
    # Empty / zero means "inherit the global AppConfig value".
    src_lang: str = ""
    dst_lang: str = ""
    interval_ms: int = 0
    # OCR trigger overrides.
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
    # Per-profile overlay overrides.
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
    # Luna per-game parity: executable, free-form notes, hook codes,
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
        if not profile_name_is_valid(self.name):
            raise ValueError(f"invalid profile name: {self.name!r}")
        _resolve_profiles_dir().mkdir(parents=True, exist_ok=True)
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
    def _parse_region(cls, data: dict) -> Region:
        if not isinstance(data, dict):
            return Region()
        r = data.get("region")
        if not isinstance(r, dict):
            return Region()
        try:
            return Region(
                x=int(r.get("x", 0)), y=int(r.get("y", 0)),
                w=int(r.get("w", 800)), h=int(r.get("h", 200)))
        except (TypeError, ValueError, OverflowError):
            return Region()

    @classmethod
    def _parse_extra(cls, data: dict) -> list:
        if not isinstance(data, dict):
            return []
        raw = data.get("extra_regions")
        if not isinstance(raw, (list, tuple)):
            return []
        out = []
        for r in raw:
            if not isinstance(r, dict):
                continue
            try:
                out.append({"x": int(r.get("x", 0)), "y": int(r.get("y", 0)),
                            "w": int(r.get("w", 0)), "h": int(r.get("h", 0))})
            except (TypeError, ValueError, OverflowError):
                continue
        return out

    @classmethod
    def _parse_str_list(cls, data: dict, key: str, limit: int = 32) -> list[str]:
        if not isinstance(data, dict) or limit <= 0:
            return []
        items = data.get(key)
        if not isinstance(items, (list, tuple)):
            return []
        out: list[str] = []
        for item in items:
            if item is None or isinstance(item, (dict, list, tuple, set)):
                continue
            text = str(item)
            if text.strip():
                out.append(text)
            if len(out) >= limit:
                break
        return out

    @classmethod
    def _parse_hooks(cls, data: dict) -> list[str]:
        return cls._parse_str_list(data, "hook_codes", limit=32)

    @classmethod
    def _from_mapping(cls, data, *, default_name: str) -> Profile:
        if not isinstance(data, dict):
            data = {}

        def text_field(key: str) -> str:
            return str(data.get(key, "") or "")

        return cls(
            name=str(data.get("name", default_name) or default_name),
            region=cls._parse_region(data),
            region_window_local=_bool_or(data.get("region_window_local"), False),
            src_lang=text_field("src_lang"),
            dst_lang=text_field("dst_lang"),
            interval_ms=_opt_int(data.get("interval_ms")) or 0,
            ocr_auto_mode=_canon_mode(str(data.get("ocr_auto_mode", "") or "")),
            fast_tick_ms=_opt_int(data.get("fast_tick_ms")) or 0,
            image_stability_threshold=_opt_float(data.get("image_stability_threshold")),
            image_consistency_threshold=_opt_float(data.get("image_consistency_threshold")),
            ocr_trigger_delay_ms=_opt_int(data.get("ocr_trigger_delay_ms")),
            ocr_trigger_stable_similarity=_opt_float(data.get("ocr_trigger_stable_similarity")),
            ocr_text_diff=_opt_int(data.get("ocr_text_diff")),
            overlay_anchor=text_field("overlay_anchor"),
            overlay_offset_x=_opt_int(data.get("overlay_offset_x")),
            overlay_offset_y=_opt_int(data.get("overlay_offset_y")),
            overlay_mode=text_field("overlay_mode"),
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
            overlay_text_color=text_field("overlay_text_color"),
            overlay_plate_color=text_field("overlay_plate_color"),
            overlay_src_color=text_field("overlay_src_color"),
            overlay_edge_color=text_field("overlay_edge_color"),
            overlay_font_family=text_field("overlay_font_family"),
            overlay_font_weight=text_field("overlay_font_weight"),
            overlay_text_align=text_field("overlay_text_align"),
            overlay_radius=_opt_int(data.get("overlay_radius")),
            overlay_pad_x=_opt_int(data.get("overlay_pad_x")),
            overlay_pad_y=_opt_int(data.get("overlay_pad_y")),
            overlay_line_height=_opt_float(data.get("overlay_line_height")),
            overlay_show_region_edges=_opt_bool(data.get("overlay_show_region_edges")),
            overlay_region_edge_color=text_field("overlay_region_edge_color"),
            overlay_region_edge_width=_opt_int(data.get("overlay_region_edge_width")),
            last_used=_opt_float(data.get("last_used")) or 0.0,
            created_at=_opt_float(data.get("created_at")) or 0.0,
            game_exe=text_field("game_exe"),
            game_notes=text_field("game_notes"),
            game_context_enabled=_opt_bool(data.get("game_context_enabled")),
            game_context=text_field("game_context"),
            glossary_text=text_field("glossary_text"),
            ocr_color_mode=text_field("ocr_color_mode"),
            ocr_vertical_text=_opt_bool(data.get("ocr_vertical_text")),
            hook_codes=cls._parse_hooks(data),
            extra_regions=cls._parse_extra(data),
            input_mode=text_field("input_mode"),
            hook_backend=text_field("hook_backend"),
            hook_flush_ms=_opt_int(data.get("hook_flush_ms")),
            hook_selected_threads=cls._parse_str_list(data, "hook_selected_threads", limit=32),
            wine_prefix=text_field("wine_prefix"),
        )

    @classmethod
    def load(cls, name: str) -> Profile:
        raw_name = name if isinstance(name, str) else str(name or "")
        safe_name = _safe_profile_name(raw_name)
        if _profile_name_is_path_safe(raw_name) and raw_name != safe_name:
            exact = _profile_candidate_path(raw_name)
            if exact is not None and exact.exists():
                safe_name = raw_name
        p = _profile_candidate_path(safe_name)
        if p is None:
            # Traversal-shaped name or a symlink escaping profiles_dir().
            safe_name = "default"
            p = _profile_path(safe_name)
        else:
            legacy_name = not profile_name_is_valid(safe_name)
            if legacy_name and not p.exists():
                # Missing legacy profile: preserve the historical default
                # fallback instead of surfacing an unsaveable profile name.
                safe_name = "default"
                p = _profile_path(safe_name)
        if not p.exists():
            return cls(name=safe_name)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return cls(name=safe_name)
        if not isinstance(data, dict):
            return cls(name=safe_name)
        profile = cls._from_mapping(data, default_name=safe_name)
        if profile.name != safe_name:
            profile.name = safe_name
        raw_created = data.get("created_at")
        parsed_created = _opt_float(raw_created)
        # Legacy profiles without created_at fall
        # back to file mtime; malformed timestamps keep the 0.0 default.
        if raw_created in (None, "") or parsed_created == 0.0:
            try:
                profile.created_at = float(p.stat().st_mtime)
            except Exception:
                profile.created_at = 0.0
        return profile

    @classmethod
    def from_dict(cls, data: dict) -> Profile:
        return cls._from_mapping(data, default_name="default")

    @classmethod
    def list_names(cls) -> list[str]:
        d = _resolve_profiles_dir()
        if not d.exists():
            return ["default"]
        names: list[str] = []
        for p in d.glob("*.json"):
            stem = p.stem
            if not _profile_name_is_path_safe(stem):
                continue
            candidate = _profile_candidate_path(stem, d)
            if candidate is None:
                continue
            try:
                if candidate.is_file():
                    names.append(stem)
            except OSError:
                continue
        return sorted(names) or ["default"]
