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
            title: "Configuration"
            subtitle: "Copied JSON includes API keys. Share only with people you trust."

            Flow {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Open config folder"
                    iconName: "folder-open"
                    onClicked: App.openConfigFolder()
                }
                AppButton {
                    text: "Copy config JSON"
                    iconName: "copy"
                    variant: "secondary"
                    onClicked: App.copyText(JSON.stringify(App.settings.values, null, 2))
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Onboarding"

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    text: "Reopen the guided setup wizard for capabilities, capture, languages, test translation, and hotkeys."
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                AppButton {
                    objectName: "openSetupWizardButton"
                    text: "Open setup wizard"
                    variant: "secondary"
                    onClicked: App.resetOnboarding()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Text hooking (Proton & Native)"
            subtitle: "Textractor / LunaHook behavior for offline single-player games. Configure per-game attach & threads in Profiles → Game & hooks."

            SettingRow {
                resetKey: "input_mode"
                label: "Default input mode"
                description: "OCR captures screen regions; Text Hook reads game memory; Clipboard Watch translates copied text"
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "input_mode"
                    model: ["ocr", "hook", "clipboard"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Default input mode"
                }
            }
            SettingRow {
                resetKey: "hook_backend"
                label: "Default hook backend"
                description: "Auto chooses LunaHook/TextractorCLI for Proton and CDP/Frida for native games"
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "hook_backend"
                    model: ["auto", "lunahook", "textractor", "frida", "ldpreload", "cdp", "websocket", "procmem"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Default hook backend"
                }
            }
            SettingRow {
                resetKey: "hook_flush_ms"
                label: "Text flush delay"
                description: "Milliseconds to coalesce character-by-character hook fragments"
                SettingSpinBox {
                    configKey: "hook_flush_ms"
                    from: 0; to: 2000; stepSize: 20
                    suffix: " ms"
                    Accessible.name: "Text flush delay"
                }
            }
            SettingRow {
                resetKey: "hook_skip_ocr_when_attached"
                label: "Skip OCR while hook attached"
                description: "Pause automatic screen OCR when a game hook is active (F8 still works)"
                SettingSwitch {
                    configKey: "hook_skip_ocr_when_attached"
                    Accessible.name: "Skip OCR while hook attached"
                }
            }
            SettingRow {
                resetKey: "hook_auto_reselect"
                label: "Auto-reselect saved threads"
                description: "Automatically select saved profile thread signatures on re-attach"
                SettingSwitch {
                    configKey: "hook_auto_reselect"
                    Accessible.name: "Auto-reselect saved threads"
                }
            }
            SettingRow {
                resetKey: "hook_lunahook_dir"
                label: "LunaHook directory"
                description: "Folder containing LunaHost32/64.dll and crescent-lunabridge32/64.exe"
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "hook_lunahook_dir"
                    placeholderText: "~/.local/share/crescent/hook-engines/lunahook"
                    Accessible.name: "LunaHook directory"
                }
            }
            SettingRow {
                resetKey: "hook_textractor_dir"
                label: "Textractor directory"
                description: "Folder containing x86/TextractorCLI.exe and x64/TextractorCLI.exe"
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "hook_textractor_dir"
                    placeholderText: "~/.local/share/crescent/hook-engines/textractor"
                    Accessible.name: "Textractor directory"
                }
            }
            SettingRow {
                resetKey: "hook_ws_mode"
                label: "WebSocket hook mode"
                description: "Client connects to Textractor/Agent WS server; Server listens for external texthookers"
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "hook_ws_mode"
                    model: ["client", "server"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "WebSocket hook mode"
                }
            }
            SettingRow {
                resetKey: "hook_ws_url"
                label: "WebSocket hook URL"
                description: "Endpoint for WebSocket backend (e.g. ws://127.0.0.1:6677)"
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "hook_ws_url"
                    placeholderText: "ws://127.0.0.1:6677"
                    Accessible.name: "WebSocket hook URL"
                }
            }
            SettingRow {
                label: "Native Steam launch option"
                description: "Zero-ptrace LD_PRELOAD hook for native Linux games (Pango / HarfBuzz / SDL_ttf / Unity)"
                AppButton {
                    text: "Copy: crescent --launch-hook %command%"
                    iconName: "copy"
                    variant: "secondary"
                    onClicked: App.copyText("crescent --launch-hook %command%")
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
