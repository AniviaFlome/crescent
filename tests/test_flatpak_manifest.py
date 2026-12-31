"""Flagship Flatpak packaging, host helper, sandbox detection and release wiring."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "packaging" / "flatpak" / "io.github.aniviaflome.Crescent.yml"
HELPER = ROOT / "packaging" / "flatpak" / "crescent-host-helper.sh"
BUILD_SCRIPT = ROOT / "scripts" / "build-flatpak.sh"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
APP_ID = "io.github.aniviaflome.Crescent"
# Resolve bash by absolute path once: some tests override PATH (or run inside
# the Nix sandbox where /bin/bash does not exist) before spawning scripts.
BASH = shutil.which("bash") or "bash"


def _load_manifest() -> dict:
    assert MANIFEST.is_file(), f"missing {MANIFEST}"
    data = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_manifest_core_fields_and_ocr_first_finish_args():
    data = _load_manifest()
    assert data["app-id"] == APP_ID
    assert data["runtime"] == "org.gnome.Platform"
    assert str(data["runtime-version"])
    assert data["sdk"] == "org.gnome.Sdk"
    assert data["command"] == "crescent"

    finish_args = list(data["finish-args"])
    joined = "\n".join(finish_args)
    for required in (
        "--share=network",
        "--socket=wayland",
        "--socket=x11",
        "--socket=pulseaudio",
        "--device=dri",
        "--filesystem=home",
        "--talk-name=org.freedesktop.portal.Desktop",
        "--talk-name=org.freedesktop.Flatpak",
    ):
        assert required in finish_args, f"missing finish arg: {required}"
    assert any("pipewire" in arg for arg in finish_args)
    assert "CRESCENT_FLATPAK=1" in joined
    assert "CRESCENT_HOST_HELPER=/app/bin/crescent-host-helper.sh" in joined
    assert "CRESCENT_LUNABRIDGE_DIR=/app/share/crescent/lunabridge" in joined


def test_manifest_bundles_qt_qml_pygobject_gstreamer_layer_shell_and_ocr():
    data = _load_manifest()
    modules = data["modules"]
    assert isinstance(modules, list) and modules
    names = [str(mod.get("name", "")) for mod in modules]
    lowered = "\n".join(names).lower()
    assert "gtk-layer-shell" in lowered
    assert "pyside6" in lowered
    assert "pygobject" in lowered
    assert "gstreamer" in lowered and "pipewire" in lowered
    assert "ocr" in lowered
    assert "crescent" in lowered

    raw_text = MANIFEST.read_text(encoding="utf-8")
    raw_lower = raw_text.lower()
    for marker in (
        "qt/qml",
        "qtquick",
        "pyside6",
        "pygobject",
        "pycairo",
        "gstreamer",
        "pipewire",
        "gtk-layer-shell",
        "rapidocr-onnxruntime",
        "onnxruntime",
        "opencv-python-headless",
        "numpy",
        "pillow",
        "cryptography",
    ):
        assert marker in raw_lower, f"manifest does not bundle/mention {marker}"

    # Optional heavy extras are documented as on-demand placeholders, not
    # silently omitted or forced into the OCR-first base bundle.
    for extra in (
        "manga-ocr",
        "argostranslate",
        "fugashi",
        "unidic-lite",
        "edge-tts",
        "frida",
        "tesseract",
        "extra-manga-ocr",
        "extra-argos",
        "extra-dict",
        "extra-tts",
    ):
        assert extra in raw_lower, f"missing optional extra placeholder: {extra}"
    assert "on-demand" in raw_lower or "on demand" in raw_lower


def test_manifest_installs_app_desktop_metainfo_and_host_helper():
    data = _load_manifest()
    commands = "\n".join(
        str(cmd)
        for mod in data["modules"]
        for cmd in (mod.get("build-commands") or [])
    )
    assert "packaging/flatpak/crescent-host-helper.sh" in commands
    assert "/app/bin/crescent-host-helper.sh" in commands
    assert "assets/crescent.desktop" in commands
    assert "io.github.aniviaflome.Crescent.desktop" in commands
    assert "assets/io.github.aniviaflome.Crescent.metainfo.xml" in commands
    assert "io.github.aniviaflome.Crescent.metainfo.xml" in commands
    assert "assets/crescent.svg" in commands
    assert "scripts/build-translations.sh" in commands
    assert "crescent_hook_preload.c" in commands

    # Local dir sources referenced by the manifest must exist next to it.
    for mod in data["modules"]:
        for source in mod.get("sources") or []:
            if source.get("type") == "dir":
                resolved = (MANIFEST.parent / str(source["path"])).resolve()
                assert resolved.is_dir(), f"missing manifest source dir: {resolved}"


def test_host_helper_script_syntax_safety_and_commands():
    assert HELPER.is_file()
    assert os.access(HELPER, os.X_OK)
    result = subprocess.run(
        ["bash", "-n", str(HELPER)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    text = HELPER.read_text(encoding="utf-8")
    for marker in (
        "flatpak-spawn --host",
        "install-bridge",
        "launch-native",
        "launch-wine",
        "status",
        "guide",
        "Nix fallback",
        "nix profile install github:AniviaFlome/crescent#with-hook",
        "nix run github:AniviaFlome/crescent",
    ):
        assert marker in text, marker
    # No shell eval of user input anywhere.
    assert "eval " not in text


def _fake_spawn(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "spawn.jsonl"
    fake = tmp_path / "fake-flatpak-spawn"
    fake.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "with open(os.environ['FAKE_SPAWN_LOG'], 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "sys.exit(int(os.environ.get('FAKE_SPAWN_RC', '0')))\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    return fake, log


def _spawn_calls(log: Path) -> list[list[str]]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]


def _helper_env(tmp_path: Path, fake: Path, log: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["CRESCENT_FLATPAK_SPAWN"] = str(fake)
    env["FAKE_SPAWN_LOG"] = str(log)
    env.pop("CRESCENT_HOST_HELPER_DIRECT", None)
    return env


def test_host_helper_uses_flatpak_spawn_host_and_safe_literal_args(tmp_path):
    fake, log = _fake_spawn(tmp_path)
    env = _helper_env(tmp_path, fake, log)

    res = subprocess.run(
        ["bash", str(HELPER), "status"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode == 0, res.stderr
    calls = _spawn_calls(log)
    assert len(calls) == 1
    assert calls[0][0:3] == ["--host", "--", "sh"]

    log.unlink()
    weird = "a b; $(touch /tmp/nope) *"
    res = subprocess.run(
        ["bash", str(HELPER), "launch-native", "--", "/bin/echo", weird],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode == 0, res.stderr
    calls = _spawn_calls(log)
    assert len(calls) == 1
    call = calls[0]
    assert call[0:2] == ["--host", "--"]
    assert call[5:] == ["crescent-host-helper", "/bin/echo", weird]
    assert weird not in call[4]

    # Without the explicit -- separator, and with option-like commands, the
    # helper refuses before spawning anything.
    log.unlink()
    res = subprocess.run(
        ["bash", str(HELPER), "launch-native", "/bin/echo"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode != 0
    assert not log.exists()
    res = subprocess.run(
        ["bash", str(HELPER), "launch-native", "--", "-bad-option"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode != 0
    assert not log.exists()

    # Wine launch keeps the prefix and args as separate positional parameters.
    log.unlink(missing_ok=True)
    res = subprocess.run(
        ["bash", str(HELPER), "launch-wine", "--prefix", "~/.wine",
         "--", "wine", "game.exe", "--safe-arg"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode == 0, res.stderr
    calls = _spawn_calls(log)
    assert len(calls) == 1
    assert calls[0][0:2] == ["--host", "--"]
    assert calls[0][5:] == [
        "crescent-host-helper", "~/.wine", "wine", "game.exe", "--safe-arg",
    ]

    res = subprocess.run(
        ["bash", str(HELPER), "launch-wine", "--prefix", "-evil", "--", "true"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode != 0


def test_host_helper_install_bridge_streams_bundled_exes_safely(tmp_path):
    fake, log = _fake_spawn(tmp_path)
    env = _helper_env(tmp_path, fake, log)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    for name in ("crescent-lunabridge32.exe", "crescent-lunabridge64.exe"):
        (bundle / name).write_bytes(b"MZ" + name.encode())
    env["CRESCENT_LUNABRIDGE_DIR"] = str(bundle)

    dest = "~/.local/share/crescent/hook-engines/lunahook"
    res = subprocess.run(
        ["bash", str(HELPER), "install-bridge", "--dest", dest],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode == 0, res.stderr
    calls = _spawn_calls(log)
    assert len(calls) == 2
    names = []
    for call in calls:
        assert call[0:2] == ["--host", "--"]
        assert "mkdir -p --" in call[4]
        assert dest not in call[4]
        assert call[5] == "crescent-host-helper"
        assert call[6] == dest
        names.append(call[7])
    assert sorted(names) == [
        "crescent-lunabridge32.exe", "crescent-lunabridge64.exe",
    ]

    log.unlink()
    res = subprocess.run(
        ["bash", str(HELPER), "install-bridge", "--dest", "-bad"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode != 0
    assert not log.exists()


def test_host_helper_reports_guidance_and_missing_spawn(tmp_path):
    res = subprocess.run(
        ["bash", str(HELPER), "guide"], capture_output=True, text=True,
        check=False)
    assert res.returncode == 0
    for marker in (
        "flatpak-spawn --host",
        "crescent-host-helper.sh status",
        "nix run github:AniviaFlome/crescent",
        "nix profile install github:AniviaFlome/crescent#with-hook",
    ):
        assert marker in res.stdout

    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    env = dict(os.environ)
    env["PATH"] = str(empty_bin)
    env.pop("CRESCENT_FLATPAK_SPAWN", None)
    env.pop("CRESCENT_HOST_HELPER_DIRECT", None)
    res = subprocess.run(
        [BASH, str(HELPER), "status"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode != 0
    combined = res.stdout + res.stderr
    assert "flatpak-spawn" in combined
    assert "Nix fallback" in combined
    assert "nix profile install github:AniviaFlome/crescent#with-hook" in combined


def test_build_flatpak_script_structure_and_tool_guards(tmp_path):
    assert BUILD_SCRIPT.is_file()
    assert os.access(BUILD_SCRIPT, os.X_OK)
    syntax = subprocess.run(
        ["bash", "-n", str(BUILD_SCRIPT)],
        capture_output=True, text=True, check=False)
    assert syntax.returncode == 0, syntax.stderr
    text = BUILD_SCRIPT.read_text(encoding="utf-8")
    for marker in (
        "flatpak-builder --force-clean",
        "flatpak build-bundle",
        "flatpak install --user --noninteractive --bundle",
        "--smoke",
        "--checksum",
        "--check-manifest",
        "sha256sum",
        "--help-engines",
        "--ui-smoke",
        "crescent-host-helper.sh",
        "CRESCENT_LUNABRIDGE_DIR",
        "need_tool flatpak-builder",
        "need_tool flatpak",
        "%s not found",
    ):
        assert marker in text, marker
    assert "flatpak-builder" in text and "flatpak" in text

    help_res = subprocess.run(
        ["bash", str(BUILD_SCRIPT), "--help"],
        capture_output=True, text=True, check=False)
    assert help_res.returncode == 0
    assert "--smoke" in help_res.stdout and "--checksum" in help_res.stdout

    # Checksum helper works without flatpak/flatpak-builder installed.
    dist = tmp_path / "dist"
    dist.mkdir()
    bundle = dist / "Crescent-x86_64.flatpak"
    bundle.write_bytes(b"fake-flatpak-bundle")
    checksum_file = dist / "SHA256SUMS.flatpak.txt"
    env = dict(os.environ)
    env.update({
        "CRESCENT_DIST_DIR": str(dist),
        "CRESCENT_FLATPAK_BUNDLE": str(bundle),
        "CRESCENT_FLATPAK_CHECKSUM": str(checksum_file),
    })
    res = subprocess.run(
        ["bash", str(BUILD_SCRIPT), "--checksum", str(bundle)],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode == 0, res.stderr
    expected = hashlib.sha256(bundle.read_bytes()).hexdigest()
    assert checksum_file.read_text(encoding="utf-8") == (
        f"{expected}  {bundle.name}\n")

    # Build/smoke/install fail with actionable messages, not tracebacks, when
    # flatpak/flatpak-builder are unavailable.
    tool_bin = tmp_path / "tool-bin"
    tool_bin.mkdir()
    for name in ("dirname", "bash", "grep", "basename"):
        found = shutil.which(name)
        if found:
            (tool_bin / name).symlink_to(found)
    env["PATH"] = str(tool_bin)
    env["CRESCENT_FLATPAK_BUILD_DIR"] = str(tmp_path / "build")
    env["CRESCENT_FLATPAK_REPO"] = str(tmp_path / "repo")
    env.pop("CRESCENT_HOST_HELPER_DIRECT", None)
    res = subprocess.run(
        [BASH, str(BUILD_SCRIPT), "--build"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode != 0
    assert "flatpak-builder" in res.stderr
    assert "not found" in res.stderr or "cannot build" in res.stderr

    res = subprocess.run(
        [BASH, str(BUILD_SCRIPT), "--smoke", str(bundle)],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode != 0
    assert "flatpak" in res.stderr

    # Offline manifest validation succeeds without flatpak tools.
    res = subprocess.run(
        [BASH, str(BUILD_SCRIPT), "--check-manifest"],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode == 0, res.stderr
    assert "manifest and host helper checks passed" in res.stdout


def test_sandbox_capability_detection_and_fallback_guidance(tmp_path, monkeypatch):
    from crescent.hook.setup import (
        build_hook_setup_report,
        detect_flatpak,
        flatpak_guidance,
        flatpak_guidance_text,
        flatpak_sandbox_capabilities,
    )

    info = tmp_path / ".flatpak-info"
    assert detect_flatpak(info_path=info, environ={}) is False
    info.write_text("[Application]\n", encoding="utf-8")
    assert detect_flatpak(info_path=info, environ={}) is True
    assert detect_flatpak(environ={"FLATPAK_ID": APP_ID}) is True
    assert detect_flatpak(environ={"CRESCENT_FLATPAK": "1"}) is True

    guide = flatpak_guidance()
    assert guide["host_helper"]["script"] == "crescent-host-helper.sh"
    assert "flatpak-spawn --host" in guide["host_helper"]["spawn"]
    steps = " ".join(guide["steps"])
    assert "crescent-host-helper.sh" in steps
    assert "flatpak-spawn --host" in steps
    assert "nix profile install github:AniviaFlome/crescent#with-hook" in steps
    assert "nix run github:AniviaFlome/crescent" in steps
    assert guide["nix_fallback"]["install"] == (
        "nix profile install github:AniviaFlome/crescent#with-hook")
    text = flatpak_guidance_text()
    assert "Host-helper guidance:" in text
    assert "Nix fallback" in text
    assert "crescent-host-helper.sh" in text

    helper = tmp_path / "crescent-host-helper.sh"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    helper.chmod(0o755)
    spawn = tmp_path / "flatpak-spawn"
    spawn.write_text("#!/bin/sh\n", encoding="utf-8")
    spawn.chmod(0o755)
    env = {
        "FLATPAK_ID": APP_ID,
        "CRESCENT_HOST_HELPER": str(helper),
        "CRESCENT_FLATPAK_SPAWN": str(spawn),
    }
    caps = flatpak_sandbox_capabilities(
        environ=env, info_path=tmp_path / "missing-info",
        which=lambda _name: None)
    assert caps["flatpak"] is True
    assert caps["sandbox"] == "flatpak"
    assert caps["ocr_first_available"] is True
    assert caps["host_helper_available"] is True
    assert caps["flatpak_spawn_available"] is True
    assert caps["host_helper_ready"] is True
    assert caps["host_helper_path"] == str(helper)
    assert "flatpak-spawn --host" in caps["summary"]
    assert caps["nix_fallback"]["install"] == (
        "nix profile install github:AniviaFlome/crescent#with-hook")
    assert "Nix fallback:" in caps["guidance_text"]

    # Without helper/spawn, detection still distinguishes Flatpak and offers
    # the host helper + Nix fallback instead of claiming hook readiness.
    caps2 = flatpak_sandbox_capabilities(
        environ={"FLATPAK_ID": APP_ID}, info_path=tmp_path / "missing-info",
        which=lambda _name: None)
    assert caps2["flatpak"] is True
    assert caps2["host_helper_available"] is False
    assert caps2["flatpak_spawn_available"] is False
    assert caps2["host_helper_ready"] is False
    assert "Flatpak sandbox" in caps2["summary"]
    assert "host/Nix" in caps2["summary"]
    assert "flatpak-spawn --host" in caps2["host_helper_command"]
    assert "Nix fallback" in caps2["guidance_text"]

    host_caps = flatpak_sandbox_capabilities(
        environ={}, info_path=tmp_path / "missing-info",
        which=lambda _name: None)
    assert host_caps["flatpak"] is False
    assert host_caps["sandbox"] == "none"
    assert "Host session" in host_caps["summary"]

    report = build_hook_setup_report(
        "", "", environ=env, flatpak_info_path=tmp_path / "missing-info")
    assert report.flatpak is True
    data = report.to_dict()
    assert data["sandbox"] == "flatpak"
    assert data["sandbox_capabilities"]["host_helper_path"] == str(helper)
    assert data["host_helper_ready"] is True
    assert "Flatpak" in data["summary"]


def test_controller_surfaces_flatpak_sandbox_capability_and_nix_fallback(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", "")
    monkeypatch.setenv("FLATPAK_ID", APP_ID)
    helper = tmp_path / "crescent-host-helper.sh"
    helper.write_text("#!/bin/sh\n", encoding="utf-8")
    helper.chmod(0o755)
    monkeypatch.setenv("CRESCENT_HOST_HELPER", str(helper))
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    try:
        report = ctrl.hookSetupReport
        assert report["flatpak"] is True
        assert report["sandbox"] == "flatpak"
        assert report["sandbox_capabilities"]["host_helper_path"] == str(helper)
        caps = {cap["name"]: cap for cap in ctrl.capabilities}
        sandbox = caps["Flatpak sandbox"]
        assert "OCR-first" in sandbox["detail"] or "Host hook helper" in sandbox["detail"]
        assert "Nix fallback" in sandbox["hint"]
        assert "flatpak-spawn --host" in sandbox["hint"]
        diag = ctrl.diagnosticsReport
        assert "Flatpak sandbox: yes" in diag
        assert "Host hook helper:" in diag
        assert "Nix fallback:" in diag
        assert "nix profile install github:AniviaFlome/crescent#with-hook" in diag
        assert "Host-helper guidance" in diag
    finally:
        ctrl.shutdown()


def test_qml_surfaces_runtime_sandbox_capability():
    from crescent.ui.controller import AppController

    meta = AppController.staticMetaObject
    props = [str(meta.property(i).name()) for i in range(meta.propertyCount())]
    assert "hookSetupReport" in props
    src = (ROOT / "src" / "crescent" / "ui" / "widgets" / "pages" / "profiles_page.py").read_text(
        encoding="utf-8"
    )
    assert "Text Hook" in src


def test_release_workflow_wires_flatpak_and_portable_builds():
    text = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    for marker in (
        "build-flatpak",
        "build-portable",
        "scripts/build-flatpak.sh",
        "scripts/build-portable.sh",
        "--smoke",
        "flatpak-builder",
        "org.gnome.Platform//48",
        "org.gnome.Sdk//48",
        "dist/Crescent-x86_64.flatpak",
        "dist/Crescent-x86_64.AppImage",
        "dist/crescent-linux-x86_64",
        "desktop-file-validate",
        "needs: [release-gate, build-flatpak, build-portable]",
    ):
        assert marker in text, f"release workflow missing: {marker}"
    assert "SHA256SUMS" not in text
    assert "flatpak remote-add --if-not-exists --user flathub" in text
    # The lint/test release gate remains wired before publishing.
    assert "ruff check src tests scripts" in text
    assert "python -m pytest tests/ --ignore=tests/test_ui_smoke.py -q" in text
    assert "python -m pytest tests/test_ui_smoke.py -q" in text
