"""Release documentation checks for 0.2.0 (task 7.3).

Pins required install guides, the capability matrix, complete CLI/changelog
coverage, plugin/performance consistency, current screenshots, and internal
markdown links/paths so release docs cannot drift from the shipped scripts,
flags, packaging, and artifacts.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from urllib.parse import unquote

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
README = ROOT / "README.md"
CHANGELOG = ROOT / "CHANGELOG.md"
MAIN = ROOT / "src" / "crescent" / "__main__.py"

REQUIRED_DOCS = (
    "install.md",
    "wayland.md",
    "hooks.md",
    "offline.md",
    "troubleshooting.md",
    "plugins.md",
    "performance.md",
)
SCREENSHOTS = {
    "console.png",
    "profiles.png",
    "history.png",
    "settings.png",
    "diagnostics.png",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _plain(markdown: str) -> str:
    return re.sub(r"[`*_#]", " ", markdown)


def test_required_docs_and_screenshot_directory_exist():
    for name in REQUIRED_DOCS:
        path = DOCS / name
        assert path.is_file(), f"missing release doc: docs/{name}"
        assert len(_plain(_read(path)).strip()) > 500, f"stale/empty doc: docs/{name}"
    assert (DOCS / "screenshots").is_dir()
    for name in SCREENSHOTS:
        assert (DOCS / "screenshots" / name).is_file(), f"missing screenshot: {name}"


def test_readme_capability_matrix_and_doc_links():
    readme = _read(README)
    # Existing packaging contract phrases pinned by test_packaging_metadata.
    for phrase in (
        "Crescent-Lite-x86_64.AppImage",
        "Crescent Lite limits",
        "X11/grim/wlroots",
        "no xdg-desktop-portal",
        "no GTK layer-shell",
        "Crescent-x86_64.flatpak",
        "nix profile install github:AniviaFlome/crescent",
        "#full",
    ):
        assert phrase.lower() in readme.lower(), f"README missing {phrase!r}"
    for target in (
        "docs/install.md",
        "docs/wayland.md",
        "docs/hooks.md",
        "docs/offline.md",
        "docs/troubleshooting.md",
        "docs/plugins.md",
        "docs/performance.md",
        "docs/screenshots/console.png",
        "CHANGELOG.md",
    ):
        assert target in readme, f"README does not link {target}"
    assert "![" in readme, "README should show a current screenshot"

    install = _read(DOCS / "install.md")
    for marker in (
        "Flatpak flagship",
        "Nix full",
        "Crescent Lite AppImage",
        "Crescent-x86_64.flatpak",
        "Crescent-Lite-x86_64.AppImage",
        "io.github.aniviaflome.Crescent",
        "org.gnome.Platform",
        "48",
        "scripts/build-flatpak.sh",
        "scripts/build-appimage.sh",
        "with-argos",
        "with-dict",
        "with-tts",
        "with-hook",
        "with-manga",
        "with-tesseract",
        "with-cuda",
        "no xdg-desktop-portal",
        "no GTK layer-shell",
        "WITH_MANGA",
        "WITH_ARGOS",
        "WITH_DICT",
        "WITH_TTS",
    ):
        assert marker.lower() in install.lower(), f"install.md missing {marker!r}"

    # Capability matrix: exact four columns and the flagship/Nix/Lite limits.
    section = install.split("## Capability matrix", 1)[1].split("\n## ", 1)[0]
    table_lines = [ln for ln in section.splitlines() if ln.strip().startswith("|")]
    assert len(table_lines) >= 8, "capability matrix table missing rows"
    header = [c.strip() for c in table_lines[0].strip().strip("|").split("|")]
    assert len(header) == 4
    assert any("Flatpak flagship" in c for c in header)
    assert any("Nix" in c for c in header)
    assert any("Lite AppImage" in c for c in header)
    for line in table_lines[1:]:
        if set(line.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        assert len(cols) == 4, f"malformed capability matrix row: {line}"
    rows = {}
    for line in table_lines[2:]:
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cols) == 4:
            rows[cols[0].lower()] = cols[1:]
    capture = next((v for k, v in rows.items() if "wayland capture" in k), None)
    assert capture is not None, "capability matrix lacks Wayland capture row"
    assert "portal" in capture[0].lower() and "yes" in capture[0].lower()
    assert "no xdg-desktop-portal" in capture[2].lower()
    overlay = next((v for k, v in rows.items() if "overlay" in k), None)
    assert overlay is not None
    assert "layer-shell" in overlay[0].lower()
    assert "no gtk layer-shell" in overlay[2].lower()
    hooks = next((v for k, v in rows.items() if "hook" in k), None)
    assert hooks is not None
    assert "host" in hooks[0].lower() and "sandbox" in hooks[0].lower()


def test_cli_reference_matches_actual_flags():
    source = _read(MAIN)
    actual = set(re.findall(r'add_argument\("(--[a-z0-9-]+)"', source))
    assert "--help-engines" in actual and "--engine-stdio" in actual
    # Hidden developer flags are part of the source and documented too.
    for hidden in ("--ui-shot", "--ui-dump", "--ui-page", "--ui-settings-page"):
        assert hidden in actual

    install = _read(DOCS / "install.md")
    cli = install.split("## CLI reference", 1)[1]
    for flag in sorted(actual):
        assert f"`{flag}" in cli, f"CLI reference missing source flag {flag}"
    for short in ("`-h`", "`--help`", "`--version`"):
        assert short in cli, f"CLI reference missing {short}"

    # Every documented CLI table flag must exist in __main__.py (or argparse
    # built-in help), so docs cannot invent flags.
    documented = set(re.findall(r"^\|\s*`(-[^`]+)`", cli, flags=re.MULTILINE))
    allowed_extra = {"-h", "--help"}
    for cell in documented:
        for token in re.findall(r"--[a-z0-9-]+", cell):
            assert token in actual or token in allowed_extra, (
                f"documented flag not in __main__.py: {token}")
        for short in ("-h",):
            if short in cell:
                assert short in allowed_extra

    # Referenced helper scripts in install/README exist and are executable.
    for script in (
        "scripts/run.sh",
        "scripts/build.sh",
        "scripts/build-translations.sh",
        "scripts/benchmark.py",
        "scripts/soak_test.py",
        "scripts/build-flatpak.sh",
        "scripts/build-appimage.sh",
    ):
        path = ROOT / script
        assert path.is_file(), f"documented script missing: {script}"
        assert path.stat().st_mode & 0o111, f"script not executable: {script}"
    assert "scripts/run.sh" in install


def test_changelog_has_complete_0_2_0_section():
    changelog = _read(CHANGELOG)
    assert "## [0.2.0]" in changelog
    assert "[0.2.0]: https://github.com/AniviaFlome/crescent/releases/tag/v0.2.0" in changelog
    section = changelog.split("## [0.2.0]", 1)[1].split("## [0.1.0]", 1)[0]
    assert len(section) > 5000, "0.2.0 changelog section is too thin"
    for heading in ("### Added", "### Changed", "### Fixed", "### Security"):
        assert heading in section, f"changelog missing {heading}"

    covered = (
        # Phase 1: guardrails/observability/desktop
        "Flatpak",
        "Crescent Lite AppImage",
        "with-argos",
        "with-dict",
        "with-tts",
        "with-manga",
        "with-hook",
        "#full",
        "logging_setup.py",
        "diagnostics ZIP",
        "single-instance",
        "AppStream",
        "desktop entry",
        "slow",
        "ruff",
        # Phase 2: translation/languages/files/X11
        "cache schema v2",
        "WAL",
        "Retry-After",
        "circuit",
        "language registry",
        "Markdown",
        "LRC",
        "SRT",
        "VTT",
        "ASS",
        "XGrabKey",
        "GlobalShortcuts",
        # Phase 3: providers/argos/plugins/memory
        "ProviderConfig",
        "migration",
        "Argos",
        "register()",
        "enabled_plugins",
        "translation memory",
        "TMX",
        "CSV",
        # Phase 4: portal/hooks/dict/anki/tts
        "restore token",
        "auto text-region detection",
        "one-shot OCR",
        "LunaBridge",
        "guided setup",
        "profile auto-switch",
        "host helper",
        "sandbox",
        "JMdict",
        "EDICT",
        "Yomitan",
        "fugashi",
        "Jisho",
        "AnkiConnect",
        "duplicate",
        "Piper",
        "edge-tts",
        "ducking",
        # Phase 5: UI/a11y/i18n
        "onboarding wizard",
        "Quick translate",
        "ProfileBasicsCard",
        "settings draft",
        "DictionaryPanel",
        "OverlayQuickControls",
        "Accessibility",
        "Reduce motion",
        "Turkish",
        "QTranslator",
        # Phase 6: performance
        "raw-frame",
        "BGRx",
        "coalesc",
        "RHI",
        "CRESCENT_RENDER_BACKEND",
        "benchmark.py",
        "soak_test.py",
        "performance.md",
        # Fixes/security
        "camelCase",
        "secret",
        "no-pixel",
    )
    lower_section = section.lower()
    for marker in covered:
        assert marker.lower() in lower_section, f"0.2.0 changelog missing {marker!r}"

    # Release docs task and latest packaging artifacts are mentioned.
    for marker in (
        "docs/install.md",
        "docs/wayland.md",
        "docs/hooks.md",
        "docs/offline.md",
        "docs/troubleshooting.md",
        "docs/screenshots",
        "Crescent-x86_64.flatpak",
        "Crescent-Lite-x86_64.AppImage",
    ):
        assert marker in section, f"0.2.0 changelog missing {marker!r}"


def test_guides_cover_required_topics():
    wayland = _read(DOCS / "wayland.md")
    for marker in (
        "Niri",
        "Hyprland",
        "Sway",
        "KDE",
        "GNOME",
        "crescent --trigger",
        "crescent --toggle-overlay",
        "crescent --toggle-pause",
        "xdg-desktop-portal",
        "PipeWire",
        "gtk-layer-shell",
        "layer=overlay",
        "restore token",
        "portal_restore_tokens.json",
        "window-local",
        "GlobalShortcuts",
        "XGrabKey",
        "Pinned only",
    ):
        assert marker in wayland, f"wayland.md missing {marker!r}"

    hooks = _read(DOCS / "hooks.md")
    for marker in (
        "crescent-host-helper.sh",
        "flatpak-spawn --host",
        "status",
        "install-bridge",
        "launch-native",
        "launch-wine",
        "guide",
        "crescent --launch-hook",
        "LunaHost32.dll",
        "TextractorCLI.exe",
        "--hook-list",
        "--hook-attach",
        "--hook-scan",
        "--hook-json",
        "lunahook",
        "textractor",
        "frida",
        "cdp",
        "procmem",
        "clipboard",
        "websocket",
        "profile_auto_switch",
        "nix profile install github:AniviaFlome/crescent#with-hook",
        "CRESCENT_LUNABRIDGE_DIR",
        "CRESCENT_FLATPAK_SPAWN",
    ):
        assert marker in hooks, f"hooks.md missing {marker!r}"

    offline = _read(DOCS / "offline.md")
    for marker in (
        "Argos Translate",
        "argostranslate",
        "JMdict",
        "EDICT",
        "Yomitan",
        "dict_jmdict_path",
        "CRESCENT_DICT_DIR",
        "CRESCENT_YOMITAN_DIR",
        "fugashi",
        "unidic-lite",
        "Jisho",
        "Piper",
        "CRESCENT_PIPER_VOICES_DIR",
        "edge-tts",
        ".onnx",
        "v5",
        "v6-small",
        "v6-medium",
        "english",
        "korean",
        "bundled",
        "PIPER_BASE_URL",
        "translation_memory.json",
        "AnkiConnect",
        "pactl",
        "TXT",
        "SRT",
        "VTT",
        "ASS",
        "JSON",
        "LRC",
        "luna_",
        "ts_",
    ):
        assert marker in offline, f"offline.md missing {marker!r}"

    trouble = _read(DOCS / "troubleshooting.md")
    for marker in (
        "--help-engines",
        "Diagnostics",
        "crescent.log",
        "XDG_STATE_HOME",
        "Export bundle",
        "2 MiB",
        "secret.key",
        "portal_restore_tokens.json",
        "enc:v1:",
        "OCR.space",
        "ocr.space",
        "Cloud Vision",
        "edge-tts",
        "Jisho",
        "no telemetry",
        "redact",
        "loopback",
        "127.0.0.1",
        "RapidOCR",
        "MangaOCR",
        "Tesseract",
        "script",
        "wayland",
        "CRESCENT_RENDER_BACKEND",
    ):
        assert marker.lower() in trouble.lower(), f"troubleshooting.md missing {marker!r}"


def test_plugins_and_performance_docs_match_code_and_scripts():
    plugins = _read(DOCS / "plugins.md")
    for marker in (
        "register()",
        "TranslateResult",
        "enabled_plugins",
        "plugin:<plugin-id>:<translator-id>",
        "2 MiB",
        "64",
        "clear_cache()",
        "plugin_snapshot",
        "build_plugin_translator",
        "engine_stdio",
        "no pixel data",
    ):
        assert marker in plugins, f"plugins.md missing {marker!r}"
    plugins_src = _read(ROOT / "src" / "crescent" / "plugins.py")
    for fn in (
        "def discover_plugins",
        "def plugin_snapshot",
        "def build_plugin_translator",
        "def clear_cache",
        "def parse_plugin_provider_type",
    ):
        assert fn in plugins_src
        assert fn.split()[-1] in plugins

    perf = _read(DOCS / "performance.md")
    for marker in (
        "scripts/benchmark.py",
        "scripts/soak_test.py",
        "--suite perf",
        "--check-budgets",
        "--budget KEY=VALUE",
        "--json",
        "--short",
        "--no-check-budgets",
        "performance.md",
    ):
        assert marker in perf, f"performance.md missing {marker!r}"
    benchmark_src = _read(ROOT / "scripts" / "benchmark.py")
    bench_block = benchmark_src.split("DEFAULT_BUDGETS", 1)[1].split("}", 1)[0]
    bench_keys = re.findall(r'"([a-z_]+\.[a-z0-9_]+)"', bench_block)
    assert "startup.ui_smoke_ms" in bench_keys and len(bench_keys) >= 10
    soak_src = _read(ROOT / "scripts" / "soak_test.py")
    soak_block = soak_src.split("DEFAULT_BUDGETS", 1)[1].split("}", 1)[0]
    soak_keys = re.findall(r'"([a-z_]+)"', soak_block)
    assert {"rss_growth_mb", "fd_growth", "thread_growth"} <= set(soak_keys)
    for key in bench_keys + soak_keys:
        assert key in perf, f"performance.md budget table missing {key}"
    assert "SUITES" in benchmark_src or "VALID_SUITES" in benchmark_src
    for suite in ("startup", "latency", "cache", "ui", "ocr", "pipeline", "translate"):
        assert suite in perf


def test_screenshots_are_valid_pngs_referenced_and_distinct():
    image_dir = DOCS / "screenshots"
    texts = _read(README) + "\n" + _read(DOCS / "install.md")
    digests = set()
    for name in sorted(SCREENSHOTS):
        path = image_dir / name
        data = path.read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n"), f"not a PNG: {name}"
        assert 10_000 < len(data) < 600_000, f"unexpected screenshot size: {name}"
        digests.add(hashlib.sha256(data).hexdigest())
        with Image.open(path) as img:
            assert img.format == "PNG"
            assert img.width >= 800 and img.height >= 500, (name, img.size)
            # Current screenshots are the 1180x780 default window.
            assert img.width >= 1100 and img.height >= 700, (name, img.size)
        assert name in texts, f"screenshot not referenced in README/install: {name}"
    assert len(digests) == len(SCREENSHOTS), "screenshots must not be duplicates"


def _markdown_files() -> list[Path]:
    return [README, CHANGELOG, *sorted(DOCS.rglob("*.md"))]


def test_internal_markdown_links_and_paths_resolve():
    link_re = re.compile(r"!?\[[^\]]*\]\(([^)\n]+)\)")
    broken: list[str] = []
    checked = 0
    for path in _markdown_files():
        assert path.name.endswith(".md")
        text = _read(path)
        # Strip fenced code blocks so example links/syntax aren't treated as
        # actual documentation links.
        text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
        for match in link_re.finditer(text):
            target = match.group(1).strip().strip("<>")
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            raw_path = target.split()[0]
            if not raw_path or raw_path.startswith("#"):
                continue
            raw_path = unquote(raw_path.split("#", 1)[0])
            if not raw_path:
                continue
            resolved = (path.parent / raw_path).resolve()
            checked += 1
            if not resolved.exists():
                broken.append(f"{path.relative_to(ROOT)} -> {target}")
        # Spot-check docs-referenced local script/doc paths in backticks.
        if path.parent == DOCS or path in (README, CHANGELOG):
            for ref in re.findall(r"`((?:docs/|scripts/)[A-Za-z0-9_./-]+)`", text):
                if "*" in ref or ref.endswith("/"):
                    continue
                if not (ROOT / ref).exists():
                    broken.append(f"{path.relative_to(ROOT)} mentions missing {ref}")
    assert checked >= 20, f"internal link checker only checked {checked} links"
    assert not broken, "broken internal links/paths:\n" + "\n".join(broken)
