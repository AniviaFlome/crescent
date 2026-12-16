"""Shared capture -> OCR -> translate pipeline.

The GUI worker and the headless ``--ocr-once`` path both use this package, so
they cannot drift apart. Everything here is Qt-free and safe to run off the
GUI thread; the only exception is the portal frame pull, which the controller
does on the GUI thread and passes in as ``portal_frame``.
"""
from __future__ import annotations

# Preserve the stdlib/imported top-level names the old module exposed.
import hashlib
import io
import json
import os
import re
import subprocess
import time

from ..capture.fallback import grab_region_grim, grab_region_mss, list_mss_monitors
from ..capture.region import (
    RawFrame,
    RegionSelector,
    coerce_raw_frame,
    crop_raw_frame,
    detect_textbox,
    image_size,
    image_to_png,
    raw_frame_gray,
)
from ..capture.screenshot import grab_screenshot
from ..config import (
    AppConfig,
    Profile,
    ProviderConfig,
    _json_safe,
    normalize_provider_instances,
)
from ..ocr.pipeline import OcrPipeline
from ..ocr.rapid import RapidOcrEngine
from ..ocr.recmodels import engine_name_for, prepare_rec_model, select_preset
from ..textutils import levenshtein_distance
from ..translate.chain import ChainResult, TranslationAttempt, TranslatorChain
from .capture import CaptureService, _grab_png
from .providers import (
    _UNSET,
    _effective_cfg_providers,
    _provider_config_key,
    _secret_digest,
    build_chain_from_config,
)
from .translation import TranslationPipeline
from .types import (
    CaptureResult,
    PipelineResult,
    _image_size,
    _ms,
    _png_from_bgrx,
)

__all__ = [
    "_UNSET",
    "AppConfig",
    "CaptureResult",
    "CaptureService",
    "ChainResult",
    "OcrPipeline",
    "PipelineResult",
    "Profile",
    "ProviderConfig",
    "RapidOcrEngine",
    "RawFrame",
    "RegionSelector",
    "TranslationAttempt",
    "TranslationPipeline",
    "TranslatorChain",
    "_effective_cfg_providers",
    "_grab_png",
    "_image_size",
    "_json_safe",
    "_ms",
    "_png_from_bgrx",
    "_provider_config_key",
    "_secret_digest",
    "build_chain_from_config",
    "coerce_raw_frame",
    "crop_raw_frame",
    "detect_textbox",
    "engine_name_for",
    "grab_region_grim",
    "grab_region_mss",
    "grab_screenshot",
    "hashlib",
    "image_size",
    "image_to_png",
    "io",
    "json",
    "levenshtein_distance",
    "list_mss_monitors",
    "normalize_provider_instances",
    "os",
    "prepare_rec_model",
    "raw_frame_gray",
    "re",
    "select_preset",
    "subprocess",
    "time",
]
