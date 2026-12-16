"""Root-package compatibility helpers for monkeypatched pipeline globals."""
from __future__ import annotations

import sys


def _root_attribute_override(name: str, canonical):
    """Return a monkeypatched ``crescent.pipeline`` attribute when it differs.

    Tests patch capture helpers and model preparation on the package root (the
    old single-module surface). Submodules resolve those overrides lazily
    through ``sys.modules`` so they observe them at call time without importing
    ``crescent.pipeline`` at module import time. Returning ``None`` when the
    root holds the canonical object avoids recursion.
    """
    root = sys.modules.get("crescent.pipeline")
    if root is None:
        return None
    candidate = getattr(root, name, None)
    if candidate is None or candidate is canonical:
        return None
    return candidate


def resolve_root_symbol(name: str, canonical):
    override = _root_attribute_override(name, canonical)
    return canonical if override is None else override
