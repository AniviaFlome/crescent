"""Packaging metadata: Nix variants/dependencies, Crescent Lite, release wiring."""
from __future__ import annotations

import os
import re
import subprocess
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_NIX = ROOT / "nix" / "package.nix"
FLAKE_NIX = ROOT / "flake.nix"
SHELL_NIX = ROOT / "nix" / "shell.nix"
BUILD_APPIMAGE = ROOT / "scripts" / "build-appimage.sh"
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
LITE_APPIMAGE = "Crescent-Lite-x86_64.AppImage"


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


def _step_envs(job: dict) -> dict[str, str]:
    merged: dict[str, str] = {}
    for step in job.get("steps") or []:
        env = step.get("env")
        if isinstance(env, dict):
            for key, value in env.items():
                merged[str(key)] = str(value)
    return merged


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
        "piper-tts",
    ):
        assert runtime_bin in text, f"default runtime bin missing {runtime_bin}"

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
    assert "lunabridge = final.crescent-lunabridge;" in flake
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
        "pkgs.linuxdeploy",
        "pkgs.patchelf",
        "${pyPkgs.pygobject3}/lib/python3.12/site-packages",
        "${pyPkgs.pycairo}/lib/python3.12/site-packages",
    ):
        assert marker in shell, marker


def test_lite_appimage_naming_limits_and_bundled_lunabridge():
    assert BUILD_APPIMAGE.is_file()
    assert os.access(BUILD_APPIMAGE, os.X_OK)
    syntax = subprocess.run(
        ["bash", "-n", str(BUILD_APPIMAGE)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert syntax.returncode == 0, syntax.stderr

    script = _read(BUILD_APPIMAGE)
    assert f"APP=dist/{LITE_APPIMAGE}" in script
    assert "Crescent-x86_64.AppImage" not in script
    assert "Crescent Lite" in script

    # Limits are documented in the build script and enforced by pruning the
    # portal/layer-shell Python bindings.
    flat = re.sub(r"[#\s]+", " ", script.lower())
    for phrase in (
        "x11 mss",
        "wlroots",
        "grim/slurp",
        "no xdg-desktop-portal",
        "no gtk layer-shell",
    ):
        assert phrase in flat, f"Lite script limits missing {phrase!r}"
    assert ".[portal]" not in script
    for strip_marker in (
        '"$SL"/gi',
        '"$SL"/PyGObject*',
        '"$SL"/pycairo*',
        '"$SL"/dbus_next*',
    ):
        assert strip_marker in script, f"Lite bundle does not strip {strip_marker}"

    # Explicit Lite desktop identity/host metadata.
    assert "s/^Name=Crescent$/Name=Crescent Lite/" in script
    assert "Comment=Crescent Lite" in script
    assert "no portal or layer-shell" in script
    assert "assets/crescent.desktop" in script
    assert f"{APP_ID}.metainfo.xml" in script

    # Bundled LunaBridge Windows executables + preload hook + wrapper env.
    assert "crescent-lunabridge32.exe" in script
    assert "crescent-lunabridge64.exe" in script
    assert "i686-w64-mingw32-gcc" in script
    assert "x86_64-w64-mingw32-gcc" in script
    assert "CRESCENT_LUNABRIDGE_DIR" in script
    assert "CRESCENT_ARTIFACT" in script
    assert "CRESCENT_HOOK_PRELOAD_LIB" in script
    assert "libcrescent_hook.so" in script
    assert "build-translations.sh" in script

    readme = _read(README)
    assert LITE_APPIMAGE in readme
    assert "Crescent Lite limits" in readme
    assert "X11/grim/wlroots" in readme
    assert "no xdg-desktop-portal" in readme
    assert "no GTK layer-shell" in readme


def test_release_workflow_builds_smokes_and_checksums_lite_and_flatpak():
    data = _workflow()
    jobs = data["jobs"]
    assert {"build-appimage", "build-flatpak", "publish-release"} <= set(jobs)
    raw = _read(RELEASE_WORKFLOW)
    assert "Crescent-x86_64.AppImage" not in raw

    lite = jobs["build-appimage"]
    lite_runs = _job_run_commands(lite)
    lite_env = _step_envs(lite)
    assert "bash scripts/build-appimage.sh" in lite_runs
    assert "WITH_MANGA" in lite_env and lite_env["WITH_MANGA"] == "0"
    for flag in ("WITH_ARGOS", "WITH_DICT", "WITH_TTS"):
        assert lite_env.get(flag) == "0", flag
    for command in (
        f"test -x dist/{LITE_APPIMAGE}",
        "dist/AppDir/usr/share/crescent/lunabridge/crescent-lunabridge32.exe",
        "dist/AppDir/usr/share/crescent/lunabridge/crescent-lunabridge64.exe",
        f"./dist/{LITE_APPIMAGE} --version",
        f"./dist/{LITE_APPIMAGE} --help-engines",
        f"./dist/{LITE_APPIMAGE} --ui-smoke",
        f"sha256sum {LITE_APPIMAGE} > SHA256SUMS.txt",
        "sha256sum -c SHA256SUMS.txt",
    ):
        assert command in lite_runs, command
    assert "ruff check src tests scripts" in lite_runs
    assert "python -m pytest tests/ -q" in lite_runs
    lite_uploads = [
        step["with"]["path"]
        for step in lite["steps"]
        if step.get("uses", "").startswith("actions/upload-artifact")
    ]
    assert lite_uploads
    assert f"dist/{LITE_APPIMAGE}" in str(lite_uploads[0])
    assert "dist/SHA256SUMS.txt" in str(lite_uploads[0])

    flatpak = jobs["build-flatpak"]
    flatpak_runs = _job_run_commands(flatpak)
    assert "bash scripts/build-flatpak.sh" in flatpak_runs
    assert "bash scripts/build-flatpak.sh --smoke dist/Crescent-x86_64.flatpak" in flatpak_runs
    assert "bash scripts/build-flatpak.sh --checksum dist/Crescent-x86_64.flatpak" in flatpak_runs
    assert "dist/Crescent-x86_64.flatpak" in flatpak_runs
    assert "SHA256SUMS.flatpak.txt" in str(flatpak["steps"])
    assert _read(BUILD_FLATPAK)  # script referenced by the job exists

    publish = jobs["publish-release"]
    assert set(publish.get("needs") or []) == {"build-appimage", "build-flatpak"}
    publish_runs = _job_run_commands(publish)
    assert "cat SHA256SUMS.txt SHA256SUMS.flatpak.txt > SHA256SUMS" in publish_runs
    assert "sha256sum -c SHA256SUMS" in publish_runs
    publish_step = next(
        step for step in publish["steps"] if step.get("uses", "").startswith("softprops/action-gh-release")
    )
    files = str(publish_step["with"]["files"])
    for artifact in (
        f"dist/{LITE_APPIMAGE}",
        "dist/Crescent-x86_64.flatpak",
        "dist/SHA256SUMS",
        "dist/SHA256SUMS.txt",
        "dist/SHA256SUMS.flatpak.txt",
    ):
        assert artifact in files, artifact


def test_release_version_alignment_across_pyproject_init_and_metainfo():
    pyproject = tomllib.loads(_read(PYPROJECT))
    version = pyproject["project"]["version"]
    assert version == "0.2.0"

    init_text = _read(ROOT / "src" / "crescent" / "__init__.py")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', init_text)
    assert match and match.group(1) == version

    metainfo = ET.parse(METAINFO).getroot()
    releases = metainfo.findall("releases/release")
    assert releases, "metainfo has no release entries"
    assert releases[0].attrib.get("version") == version
    assert releases[0].attrib.get("date") == "2026-12-16"

    workflow = _workflow()
    on_block = workflow.get("on", workflow.get(True))  # PyYAML parses `on` as True
    dispatch = on_block["workflow_dispatch"]["inputs"]
    assert "v0.2.0" in str(dispatch["tag"].get("description", ""))


def test_desktop_and_metainfo_consistency_for_nix_lite_and_flatpak():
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
    assert "Crescent Lite" in flat_description
    assert "X11/grim/wlroots" in flat_description
    assert "xdg-desktop-portal" in flat_description
    assert "layer-shell" in flat_description

    pkg = _read(PACKAGE_NIX)
    assert f"assets/crescent.desktop $out/share/applications/{APP_ID}.desktop" in pkg
    assert (
        f"assets/{APP_ID}.metainfo.xml $out/share/metainfo/{APP_ID}.metainfo.xml"
        in pkg
    )

    appimage = _read(BUILD_APPIMAGE)
    assert "assets/crescent.desktop" in appimage
    assert f"$APPDIR/usr/share/applications/{APP_ID}.desktop" in appimage
    assert f"$APPDIR/usr/share/metainfo/{APP_ID}.metainfo.xml" in appimage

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
