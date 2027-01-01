"""Desktop entry, AppStream metadata, and user-entry ownership tests."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
APP_ID = "io.github.aniviaflome.Crescent"


def _desktop_keys(path: Path) -> dict[str, str]:
    out = {}
    section = None
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1]
            continue
        if section == "Desktop Entry" and "=" in s:
            k, v = s.split("=", 1)
            out[k] = v
    return out


def test_appstream_metainfo_required_fields():
    path = ASSETS / f"{APP_ID}.metainfo.xml"
    tree = ET.parse(path)
    root = tree.getroot()
    assert root.tag == "component"
    assert root.attrib.get("type") == "desktop-application"
    assert root.findtext("id") == APP_ID
    assert root.findtext("metadata_license")
    assert root.findtext("project_license") == "GPL-3.0-only"
    assert root.findtext("name") == "Crescent"
    assert root.findtext("summary")
    description = root.find("description")
    assert description is not None and description.findall("p")
    launchable = root.find("launchable")
    assert launchable is not None and launchable.attrib.get("type") == "desktop-id"
    assert launchable.text == f"{APP_ID}.desktop"
    assert root.find("provides/binary").text == "crescent"
    categories = [c.text for c in root.findall("categories/category")]
    assert "Utility" in categories and "Game" in categories
    assert root.findtext("url[@type='homepage']")
    assert root.find("releases/release") is not None


def test_desktop_entry_required_keys_and_actions():
    path = ASSETS / "crescent.desktop"
    keys = _desktop_keys(path)
    for key in ("Type", "Name", "Comment", "Exec", "Icon", "Categories",
                "Keywords", "StartupWMClass"):
        assert keys.get(key), f"missing {key}"
    assert keys["Type"] == "Application"
    assert keys["Exec"] == "crescent"
    assert keys["Icon"] == "crescent"
    assert keys["StartupWMClass"] == APP_ID
    assert "Utility" in keys["Categories"]
    text = path.read_text(encoding="utf-8")
    assert "[Desktop Action CaptureOnce]" in text
    assert "Exec=crescent --ocr-once" in text
    assert "[Desktop Action ToggleOverlay]" in text
    assert "Exec=crescent --toggle-overlay" in text


def test_packaging_installs_metadata_assets():
    pkg = (ROOT / "nix" / "package.nix").read_text(encoding="utf-8")
    assert "assets/crescent.desktop" in pkg
    assert f"{APP_ID}.metainfo.xml" in pkg
    manifest = (
        ROOT / "packaging" / "flatpak" / f"{APP_ID}.yml"
    ).read_text(encoding="utf-8")
    assert "assets/crescent.desktop" in manifest
    assert f"{APP_ID}.metainfo.xml" in manifest


def _prepare_home(monkeypatch, tmp_path, *, xdg_data_dirs=""):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_DIRS", xdg_data_dirs)
    return home, home / ".local" / "share" / "applications" / f"{APP_ID}.desktop"


def test_user_entry_skipped_when_package_entry_exists(monkeypatch, tmp_path):
    import crescent.ui.app as app_mod

    data = tmp_path / "share"
    pkg_entry = data / "applications" / f"{APP_ID}.desktop"
    pkg_entry.parent.mkdir(parents=True)
    pkg_entry.write_text("[Desktop Entry]\nName=Packaged\n", encoding="utf-8")
    _home, target = _prepare_home(monkeypatch, tmp_path, xdg_data_dirs=str(data))
    app_mod._ensure_user_desktop_file()
    assert not target.exists()


def test_user_entry_created_when_missing(monkeypatch, tmp_path):
    import crescent.ui.app as app_mod

    _home, target = _prepare_home(monkeypatch, tmp_path, xdg_data_dirs=str(tmp_path / "empty"))
    app_mod._ensure_user_desktop_file()
    assert target.is_file()
    text = target.read_text(encoding="utf-8")
    assert "X-Crescent-Owned=true" in text
    assert f"StartupWMClass={APP_ID}" in text
    assert "Exec=" in text and "--ocr-once" in text


def test_foreign_user_entry_is_preserved(monkeypatch, tmp_path):
    import crescent.ui.app as app_mod

    _home, target = _prepare_home(monkeypatch, tmp_path, xdg_data_dirs=str(tmp_path / "empty"))
    target.parent.mkdir(parents=True)
    foreign = "[Desktop Entry]\nName=Unrelated App\nExec=unrelated\n"
    target.write_text(foreign, encoding="utf-8")
    app_mod._ensure_user_desktop_file()
    assert target.read_text(encoding="utf-8") == foreign


def test_user_entry_does_not_follow_symlink(monkeypatch, tmp_path):
    import crescent.ui.app as app_mod

    _home, target = _prepare_home(
        monkeypatch, tmp_path, xdg_data_dirs=str(tmp_path / "empty"))
    target.parent.mkdir(parents=True)
    victim = tmp_path / "victim.txt"
    victim.write_text("untouched", encoding="utf-8")
    target.symlink_to(victim)
    app_mod._ensure_user_desktop_file()
    assert target.is_symlink()
    assert victim.read_text(encoding="utf-8") == "untouched"


def test_owned_user_entry_is_updated(monkeypatch, tmp_path):
    import crescent.ui.app as app_mod

    _home, target = _prepare_home(monkeypatch, tmp_path, xdg_data_dirs=str(tmp_path / "empty"))
    target.parent.mkdir(parents=True)
    target.write_text(
        f"[Desktop Entry]\nName=Crescent\nExec=old\nStartupWMClass={APP_ID}\nX-Crescent-Owned=true\n",
        encoding="utf-8",
    )
    app_mod._ensure_user_desktop_file()
    text = target.read_text(encoding="utf-8")
    assert "Exec=old" not in text
    assert "Actions=CaptureOnce;ToggleOverlay;" in text
