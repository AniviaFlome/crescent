import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

AppScrollView {
    id: root
    clip: true
    rightPadding: Colors.metrics.spacing16
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: qsTr("Configuration")
            subtitle: qsTr("Copied JSON includes API keys. Share only with people you trust.")

            Flow {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: qsTr("Open config folder")
                    iconName: "folder-open"
                    onClicked: App.openConfigFolder()
                }
                AppButton {
                    text: qsTr("Copy config JSON")
                    iconName: "copy"
                    variant: "secondary"
                    onClicked: App.copyText(JSON.stringify(App.settings.values, null, 2))
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Onboarding")

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    text: qsTr("Reopen the guided setup wizard for capabilities, capture, languages, test translation, and hotkeys.")
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                AppButton {
                    objectName: "openSetupWizardButton"
                    text: qsTr("Open setup wizard")
                    variant: "secondary"
                    onClicked: App.resetOnboarding()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Text hooking for Proton and Native")
            subtitle: qsTr("Textractor / LunaHook behavior for offline single-player games. Configure per-game attach & threads in Profiles → Game & hooks.")

            SettingRow {
                resetKey: "input_mode"
                label: qsTr("Default input mode")
                description: qsTr("OCR captures screen regions; Text Hook reads game memory; Clipboard Watch translates copied text")
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "input_mode"
                    model: ["ocr", "hook", "clipboard"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Default input mode")
                }
            }
            SettingRow {
                resetKey: "hook_backend"
                label: qsTr("Default hook backend")
                description: qsTr("Auto chooses LunaHook/TextractorCLI for Proton and CDP/Frida for native games")
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "hook_backend"
                    model: ["auto", "lunahook", "textractor", "frida", "ldpreload", "cdp", "websocket", "procmem"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Default hook backend")
                }
            }
            SettingRow {
                resetKey: "hook_flush_ms"
                label: qsTr("Text flush delay")
                description: qsTr("Milliseconds to coalesce character-by-character hook fragments")
                SettingSpinBox {
                    configKey: "hook_flush_ms"
                    from: 0; to: 2000; stepSize: 20
                    suffix: " ms"
                    Accessible.name: qsTr("Text flush delay")
                }
            }
            SettingRow {
                resetKey: "hook_skip_ocr_when_attached"
                label: qsTr("Skip OCR while hook attached")
                description: qsTr("Pause automatic screen OCR when a game hook is active. F8 still works.")
                SettingSwitch {
                    configKey: "hook_skip_ocr_when_attached"
                    Accessible.name: qsTr("Skip OCR while hook attached")
                }
            }
            SettingRow {
                resetKey: "hook_auto_reselect"
                label: qsTr("Auto-reselect saved threads")
                description: qsTr("Automatically select saved profile thread signatures on re-attach")
                SettingSwitch {
                    configKey: "hook_auto_reselect"
                    Accessible.name: qsTr("Auto-reselect saved threads")
                }
            }
            SettingRow {
                resetKey: "hook_lunahook_dir"
                label: qsTr("LunaHook directory")
                description: qsTr("Folder containing LunaHost32/64.dll and crescent-lunabridge32/64.exe")
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "hook_lunahook_dir"
                    placeholderText: qsTr("~/.local/share/crescent/hook-engines/lunahook")
                    Accessible.name: qsTr("LunaHook directory")
                }
            }
            SettingRow {
                resetKey: "hook_textractor_dir"
                label: qsTr("Textractor directory")
                description: qsTr("Folder containing x86/TextractorCLI.exe and x64/TextractorCLI.exe")
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "hook_textractor_dir"
                    placeholderText: qsTr("~/.local/share/crescent/hook-engines/textractor")
                    Accessible.name: qsTr("Textractor directory")
                }
            }
            SettingRow {
                resetKey: "hook_ws_mode"
                label: qsTr("WebSocket hook mode")
                description: qsTr("Client connects to Textractor/Agent WS server; Server listens for external texthookers")
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "hook_ws_mode"
                    model: ["client", "server"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("WebSocket hook mode")
                }
            }
            SettingRow {
                resetKey: "hook_ws_url"
                label: qsTr("WebSocket hook URL")
                description: qsTr("Endpoint for WebSocket backend, e.g. ws://127.0.0.1:6677")
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "hook_ws_url"
                    placeholderText: qsTr("ws://127.0.0.1:6677")
                    Accessible.name: qsTr("WebSocket hook URL")
                }
            }
            SettingRow {
                label: qsTr("Native Steam launch option")
                description: qsTr("Zero-ptrace LD_PRELOAD hook for native Linux games using Pango, HarfBuzz, SDL_ttf, or Unity")
                AppButton {
                    text: qsTr("Copy: crescent --launch-hook %command%")
                    iconName: "copy"
                    variant: "secondary"
                    onClicked: App.copyText("crescent --launch-hook %command%")
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
