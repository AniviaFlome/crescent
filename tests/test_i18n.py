"""Qt localization foundation: locale preference, catalogs, tr()/qsTr()."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from crescent import config as config_module
from crescent import i18n
from crescent.config import AppConfig

ROOT = Path(__file__).resolve().parents[1]
QML_DIR = ROOT / "src" / "crescent" / "ui" / "qml"
TS_DIR = ROOT / "src" / "crescent" / "translations"
CONTROLLER = ROOT / "src" / "crescent" / "ui" / "controller.py"
CONTROLLER_TR_SOURCES = (
    CONTROLLER,
    ROOT / "src" / "crescent" / "tts" / "state.py",
    ROOT / "src" / "crescent" / "dict" / "state.py",
    ROOT / "src" / "crescent" / "anki" / "state.py",
)
ENGINE_STDIO = ROOT / "src" / "crescent" / "ui" / "engine_stdio.py"
MAIN_CLI = ROOT / "src" / "crescent" / "__main__.py"

ENUMERATED_QML = [
    "Main.qml",
    "components/AppButton.qml",
    "components/AppCheckBox.qml",
    "components/AppComboBox.qml",
    "components/AppMenu.qml",
    "components/AppMenuItem.qml",
    "components/AppScrollBar.qml",
    "components/AppScrollView.qml",
    "components/AppSlider.qml",
    "components/AppSpinBox.qml",
    "components/AppSwitch.qml",
    "components/AppTabBar.qml",
    "components/AppTextArea.qml",
    "components/AppTextField.qml",
    "components/Badge.qml",
    "components/Banner.qml",
    "components/CapturePreview.qml",
    "components/Card.qml",
    "components/ChipLabel.qml",
    "components/ColorSwatch.qml",
    "components/CommandPalette.qml",
    "components/DictionaryPanel.qml",
    "components/EditableComboBox.qml",
    "components/EmptyState.qml",
    "components/HeaderBar.qml",
    "components/HistoryDelegate.qml",
    "components/HotkeyField.qml",
    "components/IconButton.qml",
    "components/IconImage.qml",
    "components/KeycapChip.qml",
    "components/LanguageChip.qml",
    "components/MetricPanel.qml",
    "components/NavItem.qml",
    "components/OnboardingWizard.qml",
    "components/OverlayQuickControls.qml",
    "components/PageHeader.qml",
    "components/ProfileBasicsCard.qml",
    "components/ProfileHookCard.qml",
    "components/ProfileLearningCard.qml",
    "components/ProfileOverlayCard.qml",
    "components/ProfileSettingField.qml",
    "components/ProviderInstanceCard.qml",
    "components/ProviderRow.qml",
    "components/QuickTranslatePanel.qml",
    "components/ResetButton.qml",
    "components/SecretField.qml",
    "components/SectionLabel.qml",
    "components/SettingComboBox.qml",
    "components/SettingRow.qml",
    "components/SettingSlider.qml",
    "components/SettingSpinBox.qml",
    "components/SettingSwitch.qml",
    "components/SettingTextField.qml",
    "components/SignalChainCard.qml",
    "components/Sparkline.qml",
    "components/StatusBar.qml",
    "components/StatusDot.qml",
    "components/Toast.qml",
    "components/ToastHost.qml",
    "components/AnkiActions.qml",
    "components/NumericOverride.qml",
    "pages/ConsolePage.qml",
    "pages/DiagnosticsPage.qml",
    "pages/HistoryPage.qml",
    "pages/ProfilesPage.qml",
    "pages/SettingsPage.qml",
    "settings/AboutSettings.qml",
    "settings/AdvancedSettings.qml",
    "settings/CaptureSettings.qml",
    "settings/GeneralSettings.qml",
    "settings/HotkeySettings.qml",
    "settings/OcrSettings.qml",
    "settings/OverlaySettings.qml",
    "settings/TranslationSettings.qml",
]


@pytest.fixture
def cfg_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config_module, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(config_module, "profiles_dir", lambda: tmp_path / "profiles")
    return tmp_path


def _parse_ts(path: Path) -> dict[str, dict[str, dict]]:
    root = ET.parse(path).getroot()
    assert root.tag == "TS"
    out: dict[str, dict[str, dict]] = {}
    for context in root.findall("context"):
        name = context.findtext("name") or ""
        entries = out.setdefault(name, {})
        for message in context.findall("message"):
            source = message.findtext("source") or ""
            translation = message.find("translation")
            assert translation is not None
            entries[source] = {
                "text": translation.text or "",
                "type": translation.get("type") or "",
            }
    return out


def _controller_tr_sources() -> set[str]:
    sources: set[str] = set()
    for path in CONTROLLER_TR_SOURCES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "tr" and len(node.args) >= 2):
                try:
                    text = ast.literal_eval(node.args[0])
                    context = ast.literal_eval(node.args[1])
                except Exception:
                    continue
                if isinstance(text, str) and context == "AppController":
                    sources.add(text)
    return sources


# -- locale resolution / config ---------------------------------------------

def test_locale_normalization_and_resolution():
    assert i18n.normalize_locale_preference(None) == "system"
    assert i18n.normalize_locale_preference("") == "system"
    assert i18n.normalize_locale_preference("SYSTEM") == "system"
    assert i18n.normalize_locale_preference("en_US.UTF-8") == "en"
    assert i18n.normalize_locale_preference("tr_TR.UTF-8") == "tr"
    assert i18n.normalize_locale_preference("Turkish") == "tr"
    assert i18n.normalize_locale_preference("de_DE") == "system"
    assert i18n.normalize_locale_preference("bogus") == "system"

    assert i18n.resolve_locale("tr") == "tr"
    assert i18n.resolve_locale("en") == "en"
    assert i18n.resolve_locale("system", env={"LANG": "tr_TR.UTF-8"}) == "tr"
    assert i18n.resolve_locale("system", env={"LC_ALL": "tr_TR.UTF-8"}) == "tr"
    assert i18n.resolve_locale("system", env={"LANG": "en_US.UTF-8"}) == "en"
    assert i18n.resolve_locale("system", env={"LANG": "C.UTF-8"}) == "en"
    assert i18n.resolve_locale("system", env={"LANG": "de_DE.UTF-8"}) == "en"
    assert i18n.detect_system_locale({"LC_MESSAGES": "tr_TR"}) == "tr"
    assert "system" in i18n.available_locales()
    assert set(i18n.translation_locales()) >= {"en", "tr"}


def test_locale_config_defaults_roundtrip_and_validation(cfg_dir):
    assert AppConfig().locale == "system"
    assert AppConfig(locale="tr").locale == "tr"
    assert AppConfig(locale="bogus").locale == "system"
    assert AppConfig.from_dict({"locale": "tr_TR.UTF-8"}).locale == "tr"
    assert AppConfig.from_dict({"locale": "de_DE"}).locale == "system"
    assert AppConfig.from_dict({"locale": 42}).locale == "system"

    cfg = AppConfig(locale="tr")
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.locale == "tr"

    (cfg_dir / "config.json").write_text(
        json.dumps({"locale": "nonsense"}), encoding="utf-8")
    assert AppConfig.load().locale == "system"
    (cfg_dir / "config.json").write_text(
        json.dumps({"locale": "en_US"}), encoding="utf-8")
    assert AppConfig.load().locale == "en"


def test_locale_logging_safe_summary_includes_locale():
    from crescent.logging_setup import _safe_config_summary

    summary = _safe_config_summary(AppConfig(locale="tr"))
    assert summary["locale"] == "tr"


def test_settings_editor_locale_draft_semantics(qapp, cfg_dir):
    from crescent.ui.editors import SettingsEditor

    cfg = AppConfig(locale="en")
    editor = SettingsEditor(cfg)
    assert editor.values["locale"] == "en"
    assert not editor.dirty
    editor.setValue("locale", "tr")
    assert editor.values["locale"] == "tr"
    assert editor.dirty
    assert cfg.locale == "en"       # draft only until Save
    editor.setValue("locale", "tr_TR.UTF-8")
    assert editor.values["locale"] == "tr"
    editor.setValue("locale", "bogus")
    assert editor.values["locale"] == "system"
    editor.revert()
    assert editor.values["locale"] == "en"
    assert not editor.dirty
    editor.setValue("locale", "tr")
    editor.save()
    assert cfg.locale == "tr"
    assert AppConfig.load().locale == "tr"


# -- catalogs ----------------------------------------------------------------

def test_english_and_turkish_catalogs_are_valid_and_cover_sources():
    en_path = TS_DIR / "crescent_en.ts"
    tr_path = TS_DIR / "crescent_tr.ts"
    assert en_path.is_file() and tr_path.is_file()
    en = _parse_ts(en_path)
    tr = _parse_ts(tr_path)
    assert set(en) == set(tr)
    assert len(en) > 40
    en_pairs = {(c, s) for c, m in en.items() for s in m}
    tr_pairs = {(c, s) for c, m in tr.items() for s in m}
    assert en_pairs == tr_pairs

    # English source catalog carries every source string verbatim.
    for context, messages in en.items():
        for source, entry in messages.items():
            assert entry["text"] == source, (context, source)

    # Turkish catalog has genuine translated entries across major surfaces.
    translated_pairs = [
        (c, s) for c, m in tr.items() for s, e in m.items()
        if e["text"] and e["type"] != "unfinished"
    ]
    assert len(translated_pairs) >= 1000
    for context in tr:
        assert any(
            e["text"] and e["type"] != "unfinished"
            for e in tr[context].values()
        ), f"no Turkish translations for context {context}"

    required = [
        ("AppController", "Settings saved", "Ayarlar kaydedildi"),
        ("AppController", "Profile saved", "Profil kaydedildi"),
        ("AppController", "Created profile '{arg0}'", None),
        ("ConsolePage", "Start translating", "Çevirmeyi başlat"),
        ("ConsolePage", "Capture once", "Bir kez yakala"),
        ("SettingsPage", "Settings", "Ayarlar"),
        ("SettingsPage", "General", "Genel"),
        ("GeneralSettings", "Language", "Dil"),
        ("HeaderBar", "Active profile", "Etkin profil"),
        ("AppTabBar", "Profiles", "Profiller"),
        ("Labels", "Auto", "Otomatik"),
        ("Labels", "System", "Sistem"),
        ("Labels", "English", "İngilizce"),
        ("OnboardingWizard", "Next", "İleri"),
        ("QuickTranslatePanel", "Translate", "Çevir"),
    ]
    for context, source, expected in required:
        entry = tr[context][source]
        assert entry["text"] and entry["text"] != source, (context, source)
        if expected:
            assert entry["text"] == expected

    # Controller Python strings are present in the AppController catalog.
    controller_sources = _controller_tr_sources()
    assert controller_sources
    for source in controller_sources:
        assert source in tr["AppController"], source


def test_translation_catalogs_compiled_and_packaged():
    for name in ("crescent_en.qm", "crescent_tr.qm"):
        qm = TS_DIR / name
        assert qm.is_file() and qm.stat().st_size > 0, name
        tr = i18n.load_translator("tr" if "tr" in name else "en")
        assert tr is not None

    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"translations/*.qm"' in pyproject
    shell_nix = (ROOT / "nix" / "shell.nix").read_text(encoding="utf-8")
    assert "qt6.qttools" in shell_nix
    package_nix = (ROOT / "nix" / "package.nix").read_text(encoding="utf-8")
    assert "qt6.qttools" in package_nix
    assert "scripts/build-translations.sh" in package_nix
    assert "preBuild" in package_nix
    appimage = (ROOT / "scripts" / "build-appimage.sh").read_text(encoding="utf-8")
    assert "build-translations.sh" in appimage


def test_build_translations_script_compiles_and_has_missing_tool_fallback(tmp_path):
    script_src = ROOT / "scripts" / "build-translations.sh"
    assert script_src.is_file() and os.access(script_src, os.X_OK)

    # Work against an isolated copy so tests never rewrite repo artifacts.
    work = tmp_path / "repo"
    (work / "scripts").mkdir(parents=True)
    (work / "src" / "crescent" / "translations").mkdir(parents=True)
    shutil.copy2(script_src, work / "scripts" / "build-translations.sh")
    for path in TS_DIR.glob("*.ts"):
        shutil.copy2(path, work / "src" / "crescent" / "translations" / path.name)
    for path in TS_DIR.glob("*.qm"):
        shutil.copy2(path, work / "src" / "crescent" / "translations" / path.name)

    # Normal run: compiles when lrelease exists, otherwise keeps committed .qm.
    res = subprocess.run(
        ["bash", str(work / "scripts" / "build-translations.sh")],
        capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    for suffix in ("en", "tr"):
        qm = work / "src" / "crescent" / "translations" / f"crescent_{suffix}.qm"
        assert qm.is_file() and qm.stat().st_size > 0

    # Simulated missing lrelease: fallback succeeds with committed .qm.
    env = dict(os.environ)
    env["LRELEASE"] = "/bin/false"
    res = subprocess.run(
        ["bash", str(work / "scripts" / "build-translations.sh")],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode == 0, res.stderr
    assert "keeping committed .qm" in (res.stdout + res.stderr)

    # Missing tool and missing committed catalog fails clearly, not silently.
    for qm in (work / "src" / "crescent" / "translations").glob("*.qm"):
        qm.unlink()
    res = subprocess.run(
        ["bash", str(work / "scripts" / "build-translations.sh")],
        capture_output=True, text=True, check=False, env=env)
    assert res.returncode != 0
    assert "lrelease unavailable" in res.stderr

    lrelease = shutil.which("lrelease")
    if lrelease:
        out = tmp_path / "compiled.qm"
        compiled = subprocess.run(
            [lrelease, str(TS_DIR / "crescent_tr.ts"), "-qm", str(out)],
            capture_output=True, text=True, check=False)
        assert compiled.returncode == 0, compiled.stderr
        from PySide6.QtCore import QTranslator

        translator = QTranslator()
        assert translator.load(str(out))
        assert translator.translate(
            "AppController", "Settings saved") == "Ayarlar kaydedildi"


# -- runtime translator and tr() --------------------------------------------

def test_tr_helper_loads_translator_and_falls_back(qapp, monkeypatch):
    monkeypatch.setenv("LANG", "tr_TR.UTF-8")
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)
    try:
        assert i18n.apply_locale("tr") == "tr"
        assert i18n.installed_locale() == "tr"
        assert i18n.tr("Settings saved", "AppController") == "Ayarlar kaydedildi"
        assert i18n.tr("Missing source string", "AppController") == "Missing source string"
        assert i18n.tr("", "AppController") == ""
        assert i18n.tr("Generic untranslated") == "Generic untranslated"

        assert i18n.apply_locale("en") == "en"
        assert i18n.tr("Settings saved", "AppController") == "Settings saved"
        assert i18n.load_translator("tr") is not None
        assert i18n.load_translator("tr", search_paths=[]) is None
        assert i18n.apply_locale("tr", search_paths=[]) == "tr"
        assert i18n.tr("Settings saved", "AppController") == "Settings saved"
    finally:
        i18n.uninstall_translator()
        i18n._installed_locale = None
        i18n._installed_preference = None


def test_translation_search_paths_and_bundled_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CRESCENT_TRANSLATIONS_DIR", str(tmp_path))
    paths = i18n.translation_search_paths()
    assert paths[0] == tmp_path
    assert i18n.bundled_translations_dir() in paths
    assert i18n.translations_dir() == i18n.bundled_translations_dir()
    assert i18n.translation_filename("tr") == "crescent_tr.qm"
    assert i18n.translation_file("tr").name == "crescent_tr.qm"
    assert (TS_DIR / "crescent_tr.qm").is_file()


# -- static QML / controller localization coverage ---------------------------

def test_enumerated_qml_files_use_qsTr_for_user_visible_strings():
    for rel in ENUMERATED_QML:
        assert (QML_DIR / rel).is_file(), rel

    direct_display = re.compile(
        r"(?:^|\s)(?:text|title|subtitle|label|description|placeholderText|"
        r"tooltip|actionText|Accessible\.name|Accessible\.description|"
        r"ToolTip\.text)\s*:\s*\"[^\"]*[A-Za-z]")
    for rel in ENUMERATED_QML:
        source = (QML_DIR / rel).read_text(encoding="utf-8")
        for lineno, line in enumerate(source.splitlines(), 1):
            if line.lstrip().startswith("//"):
                continue
            assert not direct_display.search(line), (
                f"untranslated display literal {rel}:{lineno}: {line.strip()}")

    # Core pages/components actually invoke qsTr with real strings.
    qmlish = [p for p in QML_DIR.rglob("*.qml")]
    total_qs_tr = sum(p.read_text(encoding="utf-8").count("qsTr(") for p in qmlish)
    assert total_qs_tr > 700
    for rel in (
        "Main.qml", "components/HeaderBar.qml", "components/StatusBar.qml",
        "components/OnboardingWizard.qml", "components/CommandPalette.qml",
        "components/QuickTranslatePanel.qml", "components/DictionaryPanel.qml",
        "components/ProfileBasicsCard.qml", "components/ProviderInstanceCard.qml",
        "pages/ConsolePage.qml", "pages/DiagnosticsPage.qml",
        "pages/HistoryPage.qml", "pages/ProfilesPage.qml",
        "pages/SettingsPage.qml", "settings/GeneralSettings.qml",
        "settings/AboutSettings.qml", "settings/AdvancedSettings.qml",
        "settings/CaptureSettings.qml", "settings/HotkeySettings.qml",
        "settings/OcrSettings.qml", "settings/OverlaySettings.qml",
        "settings/TranslationSettings.qml",
    ):
        assert "qsTr(" in (QML_DIR / rel).read_text(encoding="utf-8"), rel

    labels = (QML_DIR / "components" / "Labels.js").read_text(encoding="utf-8")
    assert "function options()" in labels
    assert 'qsTr("Auto")' in labels
    assert 'qsTr("System")' in labels
    assert 'qsTr("Türkçe")' in labels
    assert 'return "Plugin"' not in labels


def test_controller_ui_messages_use_tr_and_cli_protocol_stay_english():
    source = CONTROLLER.read_text(encoding="utf-8")
    assert 'tr("Settings saved", \'AppController\')' in source or \
           'tr("Settings saved", "AppController")' in source
    assert "from ..i18n import" in source
    assert "apply_locale(" in source
    sources = _controller_tr_sources()
    for msg in (
        "Settings saved", "Profile saved", "Created profile '{arg0}'",
        "Region picker failed: {arg0}", "Nothing to speak yet",
        "Clipboard is empty", "Copied", "History cleared",
        "Translation cannot be empty", "Setup wizard opened",
    ):
        assert msg in sources, msg
    # Locale selector is wired with Save/draft semantics in General settings.
    general = (QML_DIR / "settings" / "GeneralSettings.qml").read_text(
        encoding="utf-8")
    assert 'configKey: "locale"' in general
    assert 'objectName: "localeCombo"' in general

    # CLI and the JSON-lines engine protocol keep English identifiers/output.
    cli = MAIN_CLI.read_text(encoding="utf-8")
    assert "i18n" not in cli
    assert "list OCR/translator availability" in cli
    assert "crescent: capture failed" in cli
    engine = ENGINE_STDIO.read_text(encoding="utf-8")
    assert "i18n" not in engine
    assert "malformed JSON line" in engine
    assert "pixel data must not cross the wire" in engine

    # Protocol error payloads remain English even while Turkish is installed.
    from crescent.ui.engine_stdio import PROTOCOL_VERSION, EngineStdio
    from tests.test_engine_stdio import StubController

    try:
        i18n.apply_locale("tr")
        ctrl = StubController()
        eng = EngineStdio(ctrl, wire_io=False)
        responses = eng.handle_line("{not json")
        assert responses[0]["message"] == "malformed JSON line"
        assert responses[0]["type"] == "error"
        assert responses[0]["v"] == PROTOCOL_VERSION
        eng.emitted = []
        eng._emit = lambda msg: eng.emitted.append(msg)
        snap = eng.handle_line(json.dumps({
            "v": PROTOCOL_VERSION, "type": "status", "id": "s"}))[0]
        assert snap["type"] == "snapshot"
        assert snap["stage"] == "idle"
        assert "provider_details" in snap
    finally:
        i18n.uninstall_translator()
        i18n._installed_locale = None
        i18n._installed_preference = None


# -- runtime Turkish UI behavior ---------------------------------------------

_TURKISH_UI_PROBE = r"""
import json, os, sys
from pathlib import Path
from PySide6.QtCore import QUrl
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
from PySide6.QtWidgets import QApplication
from PySide6.QtQuick import QQuickItem

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")
QQuickStyle.setStyle("Basic")
app = QApplication([])
from crescent import i18n
from crescent.ui.controller import AppController
from crescent.ui.icons import CaptureImageProvider, IconProvider
from crescent.ui.theme import Colors

root = Path(sys.argv[1])
controller = AppController(headless=True)
controller.processRequested.disconnect()
qmlRegisterSingletonInstance(AppController, "Crescent", 1, 0, "App", controller)
qmlRegisterSingletonInstance(Colors, "Crescent", 1, 0, "Colors", controller.colors)
engine = QQmlApplicationEngine()
i18n.register_engine(engine)
engine.addImageProvider("icons", IconProvider())
engine.addImageProvider("capture", CaptureImageProvider(controller))
warnings = []
engine.warnings.connect(lambda items: warnings.extend(str(i.toString()) for i in items))
engine.load(QUrl.fromLocalFile(str(root / "Main.qml")))
app.processEvents()
window = engine.rootObjects()[0]


def texts(name):
    pending = [window.contentItem()]
    found = None
    while pending:
        item = pending.pop()
        if item.objectName() == name:
            found = item
            break
        pending.extend(item.childItems())
    if found is None:
        return []
    out = []
    pending = [found]
    while pending:
        item = pending.pop()
        if str(item.metaObject().className()).startswith("QQuickText"):
            out.append(str(item.property("text") or ""))
        pending.extend(item.childItems())
    return out


tr_tab = texts("navigationPage3")
i18n.apply_locale("en", engine=engine)
app.processEvents()
en_tab = texts("navigationPage3")
i18n.apply_locale("tr", engine=engine)
app.processEvents()
tr_again = texts("navigationPage3")
toasts = []
controller.toastRequested.connect(toasts.append)
i18n.apply_locale("tr")
controller.clearContext()
app.processEvents()
print(json.dumps({
    "tr_tab": tr_tab, "en_tab": en_tab, "tr_again": tr_again,
    "toasts": toasts, "warnings": warnings,
    "locale_prop": controller.localePreference,
    "resolved": controller.resolvedLocale,
}, ensure_ascii=False))
controller.shutdown()
engine.deleteLater()
app.processEvents()
"""


def test_turkish_locale_translates_real_qml_and_controller_messages(tmp_path):
    pytest.importorskip("PySide6.QtQml")
    cfg_dir = tmp_path / "config" / "crescent"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.json").write_text(json.dumps({
        "locale": "tr",
        "onboarding_completed": True,
        "onboarding_done": True,
        "onboarding_wizard_version": 1,
        "config_version": 2,
    }), encoding="utf-8")
    env = dict(os.environ)
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["QT_QUICK_BACKEND"] = "software"
    env["QML_DISABLE_DISK_CACHE"] = "1"
    env["LANG"] = "en_US.UTF-8"
    env["XDG_STATE_HOME"] = str(tmp_path / "state")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    res = subprocess.run(
        [sys.executable, "-c", _TURKISH_UI_PROBE, str(QML_DIR)],
        capture_output=True, text=True, timeout=120, env=env, check=False)
    assert res.returncode == 0, res.stderr
    # Real app startup loads Turkish at startup and
    # exits cleanly without QML warnings.
    smoke = subprocess.run(
        [sys.executable, "-m", "crescent", "--ui-smoke"],
        capture_output=True, text=True, timeout=120, env=env, check=False)
    assert smoke.returncode == 0, smoke.stderr
    assert "QML warning" not in smoke.stderr, smoke.stderr
    data = json.loads(res.stdout.strip().splitlines()[-1])
    assert "Ayarlar" in data["tr_tab"], data
    assert "Settings" in data["en_tab"], data
    assert "Ayarlar" in data["tr_again"], data
    assert "Bağlam zaten boş" in data["toasts"], data
    assert not data["warnings"], data["warnings"]
    assert data["locale_prop"] == "tr"
    assert data["resolved"] == "tr"
