"""Hook engine setup/validation report and Flatpak guidance tests."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from crescent.hook.setup import (
    build_hook_setup_report,
    detect_flatpak,
    find_bundled_bridge,
    flatpak_guidance,
    flatpak_guidance_text,
    install_bundled_bridge,
)
from crescent.hook.wine_env import discover_wine_engines


def _make_pe(path: Path, arch: int) -> Path:
    machine = 0x014C if arch == 32 else 0x8664
    buf = bytearray(0x100)
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, 0x80)
    buf[0x80:0x84] = b"PE\x00\x00"
    struct.pack_into("<H", buf, 0x84, machine)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(buf))
    return path


def _make_layout(root: Path, *, luna: bool = True, textractor: bool = True) -> None:
    if luna:
        _make_pe(root / "lunahook" / "x86" / "LunaHost32.dll", 32)
        _make_pe(root / "lunahook" / "x86" / "LunaHook32.dll", 32)
        _make_pe(root / "lunahook" / "x86" / "crescent-lunabridge32.exe", 32)
        _make_pe(root / "lunahook" / "x64" / "LunaHost64.dll", 64)
        _make_pe(root / "lunahook" / "x64" / "LunaHook64.dll", 64)
        _make_pe(root / "lunahook" / "x64" / "crescent-lunabridge64.exe", 64)
    if textractor:
        _make_pe(root / "textractor" / "x86" / "TextractorCLI.exe", 32)
        _make_pe(root / "textractor" / "x64" / "TextractorCLI.exe", 64)


def _env(monkeypatch, tmp_path: Path, *, wine: bool = True) -> Path:
    xdg_data = tmp_path / "xdg-data"
    xdg_data.mkdir()
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg_data))
    monkeypatch.setenv("XDG_DATA_DIRS", "")
    monkeypatch.delenv("CRESCENT_LUNABRIDGE_DIR", raising=False)
    monkeypatch.delenv("FLATPAK_ID", raising=False)
    if wine:
        bindir = tmp_path / "bin"
        bindir.mkdir()
        wine_exe = bindir / "wine"
        wine_exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        wine_exe.chmod(0o755)
        monkeypatch.setenv("PATH", str(bindir))
    return xdg_data


def test_setup_report_valid_custom_and_xdg_layout(tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path)
    custom = tmp_path / "custom"
    _make_layout(custom)
    report = build_hook_setup_report(str(custom / "lunahook"), str(custom / "textractor"))
    assert report.flatpak is False
    assert report.lunahook["ok"] is True
    assert report.lunahook["usable"] is True
    assert report.lunahook["missing"] == []
    assert report.lunahook["issues"] == []
    assert report.lunahook["found"]["host32"].endswith("LunaHost32.dll")
    assert report.lunahook["found"]["bridge64"].endswith("crescent-lunabridge64.exe")
    assert report.textractor["ok"] is True
    assert report.textractor["usable"] is True
    assert report.textractor["found"]["cli32"].endswith("x86/TextractorCLI.exe")
    data = report.to_dict()
    assert data["ready"] is True
    assert data["sandboxed"] is False
    assert "LunaHook: ready" in data["summary"]


def test_setup_report_reports_exact_missing_files_per_backend_arch(tmp_path, monkeypatch):
    xdg_data = _env(monkeypatch, tmp_path)
    report = build_hook_setup_report("", "")
    assert report.lunahook["ok"] is False
    assert report.textractor["ok"] is False

    user_luna = xdg_data / "crescent" / "hook-engines" / "lunahook"
    user_tr = xdg_data / "crescent" / "hook-engines" / "textractor"
    missing = set(report.lunahook["missing"])
    assert str(user_luna / "LunaHost32.dll") in missing
    assert str(user_luna / "LunaHook32.dll") in missing
    assert str(user_luna / "crescent-lunabridge32.exe") in missing
    assert str(user_luna / "LunaHost64.dll") in missing
    assert str(user_luna / "crescent-lunabridge64.exe") in missing
    assert report.lunahook["arch"]["32"]["ok"] is False
    assert report.lunahook["arch"]["32"]["missing"]
    assert any(
        item["file"] == "LunaHost32.dll" and item["arch"] == 32
        for item in report.lunahook["missing_files"])

    tr_missing = set(report.textractor["missing"])
    assert str(user_tr / "x86" / "TextractorCLI.exe") in tr_missing
    assert str(user_tr / "x64" / "TextractorCLI.exe") in tr_missing
    assert "TextractorCLI.exe" in report.textractor["missing_text"]
    assert "missing" in report.to_dict()["lunahook"]["guidance_text"].lower()


def test_setup_report_finds_bundled_bridge_alongside_xdg_dlls(tmp_path, monkeypatch):
    xdg_data = _env(monkeypatch, tmp_path)
    xdg_luna = xdg_data / "crescent" / "hook-engines" / "lunahook"
    _make_pe(xdg_luna / "LunaHost32.dll", 32)
    _make_pe(xdg_luna / "LunaHook32.dll", 32)
    _make_pe(xdg_luna / "LunaHost64.dll", 64)
    _make_pe(xdg_luna / "LunaHook64.dll", 64)
    bundled = tmp_path / "bundled"
    _make_pe(bundled / "crescent-lunabridge32.exe", 32)
    _make_pe(bundled / "crescent-lunabridge64.exe", 64)
    monkeypatch.setenv("CRESCENT_LUNABRIDGE_DIR", str(bundled))

    report = build_hook_setup_report("", "")
    assert report.lunahook["ok"] is True
    assert report.lunahook["found"]["host32"].startswith(str(xdg_luna))
    assert report.lunahook["found"]["bridge32"].startswith(str(bundled))
    assert set(report.bundled_bridge) == {"bridge32", "bridge64"}
    assert find_bundled_bridge()["bridge32"].startswith(str(bundled))

    # wine_env discovery also resolves the packaged bridge location.
    discovered = discover_wine_engines("", "")["lunahook"]
    assert discovered["bridge32"].startswith(str(bundled))
    assert discovered["host32"].startswith(str(xdg_luna))


def test_setup_report_detects_arch_mismatch_and_invalid_pe(tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path)
    custom = tmp_path / "luna"
    # 32-bit set: host is wrong bitness, hook is not a PE, bridge is valid.
    _make_pe(custom / "LunaHost32.dll", 64)
    (custom / "LunaHook32.dll").write_bytes(b"not-a-pe")
    _make_pe(custom / "crescent-lunabridge32.exe", 32)
    report = build_hook_setup_report(str(custom), "")
    assert report.lunahook["ok"] is False
    arch32 = report.lunahook["arch"]["32"]
    assert arch32["ok"] is False
    kinds = {issue["kind"] for issue in arch32["issues"]}
    assert kinds == {"arch_mismatch", "invalid_pe"}
    mismatch = next(i for i in arch32["issues"] if i["kind"] == "arch_mismatch")
    assert mismatch["expected"] == 32 and mismatch["actual"] == 64
    assert mismatch["path"].endswith("LunaHost32.dll")
    invalid = next(i for i in arch32["issues"] if i["kind"] == "invalid_pe")
    assert invalid["path"].endswith("LunaHook32.dll")
    assert "64-bit PE" in mismatch["detail"]
    assert "not a valid Windows PE" in invalid["detail"]


def test_flatpak_detection_and_host_helper_guidance(tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path)
    info = tmp_path / ".flatpak-info"
    assert detect_flatpak(info_path=info, environ={}) is False
    info.write_text("[Application]\n", encoding="utf-8")
    assert detect_flatpak(info_path=info, environ={}) is True
    assert detect_flatpak(environ={"FLATPAK_ID": "io.github.aniviaflome.Crescent"}) is True

    monkeypatch.setenv("FLATPAK_ID", "io.github.aniviaflome.Crescent")
    custom = tmp_path / "engines"
    _make_layout(custom)
    report = build_hook_setup_report(str(custom / "lunahook"), str(custom / "textractor"))
    assert report.flatpak is True
    assert report.lunahook["ok"] is True
    assert report.lunahook["usable"] is False
    assert report.textractor["usable"] is False
    assert report.ready is False
    data = report.to_dict()
    assert data["sandboxed"] is True
    assert "Flatpak" in data["summary"]
    guide = data["flatpak_guidance"]
    assert guide["steps"] and guide["limitations"]
    text = flatpak_guidance_text()
    assert flatpak_guidance()["summary"] in text
    assert "host" in text.lower()
    assert "cannot inspect host" in text.lower() or "cannot attach" in text.lower()


def test_install_bundled_bridge_copies_only_bridges(tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path)
    bundled = tmp_path / "bundled"
    _make_pe(bundled / "crescent-lunabridge32.exe", 32)
    _make_pe(bundled / "crescent-lunabridge64.exe", 64)
    (bundled / "LunaHost32.dll").write_bytes(b"do-not-copy")
    monkeypatch.setenv("CRESCENT_LUNABRIDGE_DIR", str(bundled))
    dest = tmp_path / "dest"
    copied = install_bundled_bridge(dest)
    assert len(copied) == 2
    assert (dest / "crescent-lunabridge32.exe").is_file()
    assert (dest / "crescent-lunabridge64.exe").is_file()
    assert not (dest / "LunaHost32.dll").exists()

    monkeypatch.delenv("CRESCENT_LUNABRIDGE_DIR")
    monkeypatch.setenv("XDG_DATA_DIRS", "")
    with pytest.raises(FileNotFoundError):
        install_bundled_bridge(dest)


def test_controller_surfaces_hook_setup_and_flatpak_capability(
        qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", "")
    monkeypatch.setenv("FLATPAK_ID", "io.github.aniviaflome.Crescent")
    from crescent.ui.controller import AppController

    ctrl = AppController(headless=True)
    try:
        report = ctrl.hookSetupReport
        assert report["flatpak"] is True
        assert report["lunahook"]["usable"] is False
        caps = {cap["name"]: cap for cap in ctrl.capabilities}
        assert caps["Hook: LunaHook"]["ok"] is False
        assert "Flatpak" in caps["Hook: LunaHook"]["detail"]
        diag = ctrl.diagnosticsReport
        assert "Hook setup:" in diag
        assert "Flatpak sandbox: yes" in diag
        assert "Host-helper guidance" in diag
    finally:
        ctrl.shutdown()


def test_packaging_bundles_bridge_and_environment():
    root = Path(__file__).resolve().parent.parent
    package_nix = (root / "nix" / "package.nix").read_text(encoding="utf-8")
    assert "lunabridge," in package_nix
    assert "crescent-lunabridge32.exe" in package_nix
    assert "crescent-lunabridge64.exe" in package_nix
    assert "CRESCENT_LUNABRIDGE_DIR" in package_nix
    assert "../csrc/crescent_lunabridge.c" in package_nix
    flake = (root / "flake.nix").read_text(encoding="utf-8")
    assert "lunabridge = pkgsStable.callPackage ./nix/lunabridge.nix" in flake
    assert "inherit buildId lunabridge onnxruntimeGpu;" in flake
    assert "lunabridge = final.crescent-lunabridge;" in flake
    appimage = (root / "scripts" / "build-appimage.sh").read_text(encoding="utf-8")
    assert "crescent-lunabridge32.exe" in appimage
    assert "crescent-lunabridge64.exe" in appimage
    assert "i686-w64-mingw32-gcc" in appimage
    assert "CRESCENT_LUNABRIDGE_DIR" in appimage
    qml_dir = root / "src" / "crescent" / "ui" / "qml"
    qml = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (
            qml_dir / "pages" / "ProfilesPage.qml",
            qml_dir / "components" / "ProfileHookCard.qml",
            qml_dir / "components" / "ProfileBasicsCard.qml",
            qml_dir / "components" / "ProfileOverlayCard.qml",
            qml_dir / "components" / "ProfileLearningCard.qml",
        )
    )
    for marker in (
        "hookSetupRefreshButton", "hookSetupInstallBridgeButton",
        "hookSetupFlatpakBanner", "hookSetupLunaMissing",
        "hookSetupTextractorMissing", "profileAutoSwitchToggle",
        "refreshHookSetup", "installBundledHookBridge",
        "setProfileAutoSwitch",
    ):
        assert marker in qml, marker
