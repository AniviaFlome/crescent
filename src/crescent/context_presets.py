"""Load built-in LLM context templates from bundled Markdown files."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

TEMPLATES_DIR = Path(__file__).resolve().parent / "context_templates"


@lru_cache(maxsize=1)
def _load_presets() -> tuple[dict[str, str], ...]:
    presets: list[dict[str, str]] = []
    for path in sorted(TEMPLATES_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
        lines = text.splitlines()
        heading_index = next((i for i, line in enumerate(lines) if line.strip()), None)
        if heading_index is None:
            continue
        heading = lines[heading_index].strip()
        if not heading.startswith("# "):
            raise ValueError(f"context template {path.name} must start with '# Name'")
        name = heading[2:].strip()
        context = "\n".join(lines[heading_index + 1:]).strip()
        if not name or not context:
            raise ValueError(f"context template {path.name} needs a name and context")
        presets.append({
            "id": path.stem.lower(),
            "name": name,
            "context": context,
        })
    return tuple(presets)


def list_context_presets() -> list[dict[str, str]]:
    """Return a copy of all built-in context presets."""
    return [dict(p) for p in _load_presets()]


def get_context_preset(preset_id: str) -> dict[str, str] | None:
    """Look up a preset by id, case-insensitive."""
    key = (preset_id or "").strip().lower()
    for preset in _load_presets():
        if preset["id"] == key:
            return dict(preset)
    return None
