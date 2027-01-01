"""Packaging metadata: Nix variants/dependencies, Flatpak, release wiring."""
from __future__ import annotations

import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_NIX = ROOT / "nix" / "package.nix"
FLAKE_NIX = ROOT / "flake.nix"
SHELL_NIX = ROOT / "nix" / "shell.nix"
BUILD_FLATPAK = ROOT / "scripts" / "build-flatpak.sh"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
FLATPAK_MANIFEST = (
    ROOT / "packaging" / "flatpak" / "io.github.aniviaflome.Crescent.yml"
)
DESKTOP = ROOT / "assets" / "crescent.desktop"
METAINFO = ROOT / "assets" / "io.github.aniviaflome.Crescent.metainfo.xml"
README = ROOT / "README.md"
PYPROJECT = ROOT / "pyproject.toml"
APP_ID = "io.github.aniviaflome.Crescent"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _workflow() -> dict:
    data = yaml.safe_load(_read(RELEASE_WORKFLOW))
    assert isinstance(data, dict)
    return data


def _job_run_commands(job: dict) -> str:
    chunks = []
    for step in job.get("steps") or []:
        run = step.get("run")
        if run:
            chunks.append(str(run))
    return "\n".join(chunks)


def test_pyproject_optional_dependency_groups_match_packaging():
    data = tomllib.loads(_read(PYPROJECT))
    deps = data["project"]["dependencies"]
    extras = data["project"]["optional-dependencies"]
    joined_base = " ".join(deps)
    for core in (
        "PySide6>=6.6",
        "Pillow>=10",
        "numpy>=1.26",
        "mss>=9",
        "cryptography>=42",
    ):
        assert core in deps, core
    for heavy in (
        "argostranslate",
        "fugashi",
        "unidic-lite",
        "edge-tts",
        "frida",
        "manga-ocr",
    ):
        assert heavy not in joined_base, f"{heavy} must remain opt-in"
    assert any("rapidocr-onnxruntime" in d for d in extras["ocr"])
    assert any("argostranslate" in d for d in extras["argos"])
    assert any("fugashi" in d for d in extras["dict"])
    assert any("unidic-lite" in d for d in extras["dict"])
    assert any("edge-tts" in d for d in extras["tts"])
    assert any("frida" in d for d in extras["hook"])
    assert any("PyGObject" in d for d in extras["portal"])


def test_nix_default_package_has_core_ocr_portal_runtime_and_metadata():
    text = _read(PACKAGE_NIX)
    for marker in (
        "gtk3",
        "gtk-layer-shell",
        "gst_all_1",
        "pipewire",
        "gobject-introspection",
        "qt6.wrapQtAppsHook",
        "qt6.qttools",
        "withArgos ? false",
        "withDict ? false",
        "withHook ? false",
        "withTts ? false",
        "withManga ? false",
        "withTesseract ? false",
    ):
        assert marker in text, marker

    for dep in (
        "py.pyside6",
        "py.pillow",
        "py.numpy",
        "py.mss",
        "py.cryptography",
        "py.rapidocr-onnxruntime",
        "pyMl.onnxruntime",
        "py.opencv4",
        "py.filelock",
        "py.fsspec",
        "py.pygobject3",
        "py.pycairo",
    ):
        assert dep in text, f"default Nix package missing core dependency {dep}"

    for runtime_bin in (
        "grim",
        "slurp",
        "wl-clipboard",
        "libnotify",
        "espeak-ng",
        "speechd",
    ):
        assert runtime_bin in text, f"default runtime bin missing {runtime_bin}"
    assert "piper-tts" not in text, "piper-tts must stay an optional external dependency"

    # Translations compile before packaging and ship .qm catalogs in $out/share.
    assert "bash scripts/build-translations.sh" in text
    assert "src/crescent/translations/*.qm $out/share/crescent/translations/" in text
    assert "assets/crescent.desktop" in text
    assert f"{APP_ID}.metainfo.xml" in text
    assert "assets/crescent.svg" in text

    # Native preload hook + bundled Windows LunaHook bridge executables.
    assert "csrc/crescent_hook_preload.c" in text
    assert "libcrescent_hook.so" in text
    assert "crescent-lunabridge32.exe" in text
    assert "crescent-lunabridge64.exe" in text
    assert "CRESCENT_HOOK_PRELOAD_LIB" in text
    assert "CRESCENT_LUNABRIDGE_DIR" in text


def test_nix_optional_variants_and_full_package_wiring():
    pkg = _read(PACKAGE_NIX)
    optional_blocks = {
        "withManga": ("manga-ocr", "torch"),
        "withHook": ("frida-python",),
        "withArgos": ("argostranslate",),
        "withDict": ("fugashi", "unidic-lite"),
        "withTts": ("edge-tts",),
    }
    for flag, deps in optional_blocks.items():
        assert f"{flag} ? false" in pkg, flag
        assert f"lib.optionals {flag}" in pkg, f"{flag} dependency block missing"
        for dep in deps:
            assert dep in pkg, f"{flag} missing dependency {dep}"
    assert "lib.optionals withTesseract [ tesseract ]" in pkg

    flake = _read(FLAKE_NIX)
    expected_overrides = {
        "with-cuda": "cudaSupport = true;",
        "with-manga": "withManga = true;",
        "with-tesseract": "withTesseract = true;",
        "with-hook": "withHook = true;",
        "with-argos": "withArgos = true;",
        "with-dict": "withDict = true;",
        "with-tts": "withTts = true;",
    }
    for variant, override in expected_overrides.items():
        assert f"{variant} = crescent.override {{ {override} }};" in flake, variant
        assert override in flake
    assert "default = crescent;" in flake
    assert "inherit crescent;" in flake
    assert "inherit lunabridge;" in flake
    # The overlay builds against the consuming nixpkgs so it can reuse the
    # host's Python/Qt/OpenCV packages instead of duplicating its own stack.
    assert "crescent = final.callPackage ./nix/package.nix" in flake
    assert "crescent-lunabridge = lunabridge;" in flake
    assert "cudaPythonPackages = final.python3Packages;" in flake
    # full combines every optional stack.
    full_block = flake.split("full = crescent.override {", 1)[1].split("};", 1)[0]
    for flag in (
        "cudaSupport = true;",
        "withManga = true;",
        "withTesseract = true;",
        "withHook = true;",
        "withArgos = true;",
        "withDict = true;",
        "withTts = true;",
    ):
        assert flag in full_block, f"full variant missing {flag}"


def test_flake_checks_use_local_source_not_release_tarball():
    flake = _read(FLAKE_NIX)
    check_block = flake.split("pytest = pkg.overrideAttrs", 1)[1].split(
        "ui-smoke =", 1)[0]
    assert "src = ./.;" in check_block
    assert "fetchFromGitHub" not in check_block


def test_onnxruntime_gpu_wheels_cover_stable_and_unstable_abis():
    src = _read(ROOT / "nix" / "onnxruntime-gpu.nix")
    # nixpkgs-stable (25.11) ships Python 3.13 + CUDA 12; nixpkgs unstable
    # currently ships Python 3.14 + CUDA 13. Both overlay and flake packages
    # must have a wheel for every supported ABI.
    for key in (
        '"12-python3.12"',
        '"12-python3.13"',
        '"13-python3.13"',
        '"13-python3.14"',
    ):
        assert key in src, key
    hashes = re.findall(r'hash = "(sha256-[A-Za-z0-9+/=]+)";', src)
    assert len(hashes) >= 4
    assert len(set(hashes)) == len(hashes)


def test_dev_shell_has_packaging_translation_and_runtime_tooling():
    shell = _read(SHELL_NIX)
    for marker in (
        "pkgs.qt6.qttools",
        "pkgs.qt6.qtdeclarative",
        "pkgs.gtk3",
        "pkgs.gtk-layer-shell",
        "pkgs.gst_all_1.gstreamer",
        "pkgs.pipewire",
        "pkgs.grim",
        "pkgs.slurp",
        "pkgs.wl-clipboard",
        "pkgs.libnotify",
        "pkgs.espeak-ng",
        "pkgs.speechd",
        "${pyPkgs.pygobject3}/lib/python3.12/site-packages",
        "${pyPkgs.pycairo}/lib/python3.12/site-packages",
    ):
        assert marker in shell, marker


def test_lite_appimage_removed_and_portable_builds_wired():
    assert not (ROOT / "scripts" / "build-appimage.sh").exists()
    data = _workflow()
    jobs = data["jobs"]
    assert "build-appimage" not in jobs
    raw = _read(RELEASE_WORKFLOW)
    assert "Crescent Lite" not in raw

    readme = _read(README)
    assert "Crescent Lite" not in readme


def test_release_workflow_builds_and_smokes_flatpak_appimage_and_binary():
    data = _workflow()
    jobs = data["jobs"]
    assert {"release-gate", "build-flatpak", "build-portable", "publish-release"} <= set(jobs)
    raw = _read(RELEASE_WORKFLOW)
    assert "SHA256SUMS" not in raw

    gate = jobs["release-gate"]
    gate_runs = _job_run_commands(gate)
    assert "ruff check src tests scripts" in gate_runs
    assert "python -m pytest tests/ --ignore=tests/test_ui_smoke.py -q" in gate_runs
    assert "python -m pytest tests/test_ui_smoke.py -q" in gate_runs
    assert "Verify version matches tag" in str(gate["steps"])

    flatpak = jobs["build-flatpak"]
    flatpak_runs = _job_run_commands(flatpak)
    assert "bash scripts/build-flatpak.sh" in flatpak_runs
    assert "bash scripts/build-flatpak.sh --smoke dist/Crescent-x86_64.flatpak" in flatpak_runs
    assert "dist/Crescent-x86_64.flatpak" in flatpak_runs
    assert _read(BUILD_FLATPAK)  # script referenced by the job exists

    portable = jobs["build-portable"]
    portable_runs = _job_run_commands(portable)
    assert "bash scripts/build-portable.sh" in portable_runs
    assert "bash scripts/build-portable.sh --smoke" in portable_runs
    assert (ROOT / "scripts" / "build-portable.sh").is_file()

    publish = jobs["publish-release"]
    assert set(publish.get("needs") or []) == {"release-gate", "build-flatpak", "build-portable"}
    publish_step = next(
        step for step in publish["steps"] if step.get("uses", "").startswith("softprops/action-gh-release")
    )
    files = str(publish_step["with"]["files"])
    for artifact in (
        "dist/Crescent-x86_64.flatpak",
        "dist/Crescent-x86_64.AppImage",
        "dist/crescent-linux-x86_64",
    ):
        assert artifact in files, artifact


def test_release_version_alignment_across_pyproject_init_and_metainfo():
    pyproject = tomllib.loads(_read(PYPROJECT))
    version = pyproject["project"]["version"]
    assert version == "0.3.1"

    init_text = _read(ROOT / "src" / "crescent" / "__init__.py")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', init_text)
    assert match and match.group(1) == version

    metainfo = ET.parse(METAINFO).getroot()
    releases = metainfo.findall("releases/release")
    assert releases, "metainfo has no release entries"
    assert releases[0].attrib.get("version") == version
    assert releases[0].attrib.get("date") == "2026-12-31"

    workflow = _workflow()
    on_block = workflow.get("on", workflow.get(True))  # PyYAML parses `on` as True
    dispatch = on_block["workflow_dispatch"]["inputs"]
    assert "v0.3.1" in str(dispatch["tag"].get("description", ""))


def test_desktop_and_metainfo_consistency_for_nix_and_flatpak():
    desktop_text = _read(DESKTOP)
    keys = {}
    section = None
    for line in desktop_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
            continue
        if section == "Desktop Entry" and "=" in stripped:
            key, value = stripped.split("=", 1)
            keys[key.strip()] = value.strip()
    assert keys["Type"] == "Application"
    assert keys["Name"] == "Crescent"
    assert keys["Exec"] == "crescent"
    assert keys["Icon"] == "crescent"
    assert keys["StartupWMClass"] == APP_ID

    root = ET.parse(METAINFO).getroot()
    assert root.findtext("id") == APP_ID
    assert root.findtext("name") == keys["Name"]
    launchable = root.find("launchable")
    assert launchable is not None and launchable.text == f"{APP_ID}.desktop"
    assert root.find("provides/binary").text == keys["Exec"]
    description = " ".join(
        "".join(p.itertext()) for p in root.findall("description/p")
    )
    flat_description = re.sub(r"\s+", " ", description)
    assert "Crescent Lite" not in flat_description
    assert "portal" in flat_description
    assert "overlay" in flat_description

    pkg = _read(PACKAGE_NIX)
    assert f"assets/crescent.desktop $out/share/applications/{APP_ID}.desktop" in pkg
    assert (
        f"assets/{APP_ID}.metainfo.xml $out/share/metainfo/{APP_ID}.metainfo.xml"
        in pkg
    )

    manifest = yaml.safe_load(_read(FLATPAK_MANIFEST))
    assert manifest["app-id"] == APP_ID
    commands = "\n".join(
        str(cmd)
        for mod in manifest["modules"]
        for cmd in (mod.get("build-commands") or [])
    )
    assert "assets/crescent.desktop" in commands
    assert f"{APP_ID}.desktop" in commands
    assert f"assets/{APP_ID}.metainfo.xml" in commands
    assert f"{APP_ID}.metainfo.xml" in commands


def test_update_nix_workflow_uses_nix_update():
    wf = ROOT / ".github" / "workflows" / "update-nix.yml"
    data = yaml.safe_load(_read(wf))
    assert isinstance(data, dict)
    on_block = data.get("on", data.get(True))
    assert "release" in on_block
    assert on_block["push"]["tags"] == ["v*"]
    assert "workflow_dispatch" in on_block
    assert data.get("concurrency")
    assert data.get("permissions") == {"contents": "write"}
    job = data["jobs"]["update-nix"]
    assert job.get("timeout-minutes")
    runs = _job_run_commands(job)
    assert "nix-update" in runs
    assert "--flake crescent" in runs
