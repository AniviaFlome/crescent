"""Background pipeline worker package.

All capture/OCR/translation work happens on the ``PipelineWorker`` QObject's
thread. This ``__init__`` is the compatibility facade for the old single-module
surface: every top-level name it exposed is re-exported here with canonical
identity, and submodules resolve monkeypatched root globals lazily.
"""
from __future__ import annotations

# Preserve the stdlib/imported top-level names the old module exposed.
import json
import os
import queue
import time
import urllib.request
from pathlib import Path
from threading import Event, Lock, Thread

from PySide6.QtCore import QObject, Signal, Slot

from ...capture.imagefile import is_image_path, load_image_file
from ...capture.region import (
    raw_frame_digest,
    raw_frame_gray,
    raw_frame_signature,
)
from ...config import AppConfig, Profile, Region
from ...frame_gate import FrameGate, frame_gray, frame_signature, frame_similarity
from ...pipeline import CaptureService, TranslationPipeline
from .cancellation import InputCancellation, _JobCancelled
from .helpers import _get_json, _ms
from .pipeline_worker import PipelineWorker

__all__ = [
    "AppConfig",
    "CaptureService",
    "Event",
    "FrameGate",
    "InputCancellation",
    "Lock",
    "Path",
    "PipelineWorker",
    "Profile",
    "QObject",
    "Region",
    "Signal",
    "Slot",
    "Thread",
    "TranslationPipeline",
    "_JobCancelled",
    "_get_json",
    "_ms",
    "frame_gray",
    "frame_signature",
    "frame_similarity",
    "is_image_path",
    "json",
    "load_image_file",
    "os",
    "queue",
    "raw_frame_digest",
    "raw_frame_gray",
    "raw_frame_signature",
    "time",
    "urllib",
]
