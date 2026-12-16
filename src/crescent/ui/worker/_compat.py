"""Root-package compatibility helpers for monkeypatched worker globals."""
from __future__ import annotations

import sys


def _root_attribute_override(name: str, canonical):
    """Return a monkeypatched ``crescent.ui.worker`` attribute when it differs.

    Tests patch ``TranslationPipeline`` / ``CaptureService`` (and potentially
    other old single-module globals) on the package root. Submodules resolve
    those overrides lazily through ``sys.modules`` so they observe them at call
    time without importing ``crescent.ui.worker`` at module import time.
    """
    root = sys.modules.get("crescent.ui.worker")
    if root is None:
        return None
    candidate = getattr(root, name, None)
    if candidate is None or candidate is canonical:
        return None
    return candidate


def resolve_root_symbol(name: str, canonical):
    override = _root_attribute_override(name, canonical)
    return canonical if override is None else override
