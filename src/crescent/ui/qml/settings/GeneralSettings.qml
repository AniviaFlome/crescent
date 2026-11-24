import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

ScrollView {
    id: root
    clip: true
    rightPadding: Colors.metrics.spacing12
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: "Appearance"
            subtitle: "Catppuccin flavors and accent colors"

            SettingRow {
                label: "Theme"
                description: Colors.flavorLabel(App.settings.defaults["theme"])
                             + " is the default. System follows the desktop."
                AppComboBox {
                    Layout.preferredWidth: 180
                    model: Colors.availableFlavors
                    displayFor: function(name) { return Colors.flavorLabel(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.theme))
                    onActivated: App.setTheme(model[currentIndex])
                }
            }

            SettingRow {
                label: "Accent"
                description: "Selection, focus rings and the live indicator"
                Flow {
                    Layout.preferredWidth: 280
                    spacing: 8

                    Repeater {
                        model: Colors.availableAccents
                        ColorSwatch {
                            swatchColor: Colors.colors[modelData]
                            label: Colors.accentLabel(modelData)
                            selected: App.settings.values.accent === modelData
                            onClicked: App.setAccent(modelData)
                        }
                    }
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Live view"
            subtitle: "The translation workspace card"

            SettingRow {
                resetKey: "live_translation_pt"
                label: "Translation size"
                description: "Big translated line, in points"
                AppSpinBox {
                    from: 10; to: 48
                    suffix: " pt"
                    value: App.settings.values.live_translation_pt
                    onValueModified: App.settings.setValue("live_translation_pt", value)
                }
            }

            SettingRow {
                resetKey: "live_src_pt"
                label: "Source size"
                description: "Original line above it, in points"
                AppSpinBox {
                    from: 8; to: 32
                    suffix: " pt"
                    value: App.settings.values.live_src_pt
                    onValueModified: App.settings.setValue("live_src_pt", value)
                }
            }

            SettingRow {
                resetKey: "live_show_source"
                label: "Show source text"
                description: "Original line above the translation"
                AppSwitch {
                    checked: App.settings.values.live_show_source
                    onToggled: App.settings.setValue("live_show_source", checked)
                }
            }

            SettingRow {
                resetKey: "live_show_meta"
                label: "Show details line"
                description: "Provider · latency · OCR confidence"
                AppSwitch {
                    checked: App.settings.values.live_show_meta
                    onToggled: App.settings.setValue("live_show_meta", checked)
                }
            }

            SettingRow {
                resetKey: "live_show_pipeline"
                label: "Show signal chain"
                description: "Capture / OCR / translate latency row"
                AppSwitch {
                    checked: App.settings.values.live_show_pipeline
                    onToggled: App.settings.setValue("live_show_pipeline", checked)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Behavior"

            SettingRow {
                resetKey: "start_minimized"
                label: "Start minimized"
                description: "Open in the background"
                AppSwitch {
                    checked: App.settings.values.start_minimized
                    onToggled: App.settings.setValue("start_minimized", checked)
                }
            }

            SettingRow {
                resetKey: "close_to_tray"
                label: "Close to tray"
                description: "Closing the window keeps Crescent running in the tray"
                AppSwitch {
                    checked: App.settings.values.close_to_tray
                    onToggled: App.settings.setValue("close_to_tray", checked)
                }
            }

            SettingRow {
                label: "Minimize now"
                description: "Send the window to the background without restarting"
                AppButton {
                    text: "Minimize"
                    iconName: "chevron-down"
                    variant: "secondary"
                    onClicked: App.minimizeWindow()
                }
            }

            SettingRow {
                resetKey: "clipboard_auto_output"
                label: "Auto-output to clipboard"
                description: "Luna-style: copy results as you translate"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["off", "translation", "original", "both"]
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.clipboard_auto_output))
                    onActivated: App.settings.setValue("clipboard_auto_output", model[currentIndex])
                }
            }

            SettingRow {
                resetKey: "history_autosave"
                label: "History autosave"
                description: "Append every line to history/YYYY-MM-DD.txt"
                AppSwitch {
                    checked: App.settings.values.history_autosave
                    onToggled: App.settings.setValue("history_autosave", checked)
                }
            }
            SettingRow {
                resetKey: "network_enabled"
                label: "Local API"
                description: "127.0.0.1:45727 /api/translate + /api/dictionary"
                AppSwitch {
                    checked: App.settings.values.network_enabled
                    onToggled: { App.settings.setValue("network_enabled", checked); App.setNetworkEnabled(checked) }
                }
            }

            SettingRow {
                resetKey: "history_limit"
                label: "History limit"
                description: "Lines kept in memory and in history.jsonl"
                AppSpinBox {
                    from: 20; to: 2000; stepSize: 20
                    value: App.settings.values.history_limit
                    onValueModified: App.settings.setValue("history_limit", value)
                }
            }

            SettingRow {
                label: "Config folder"
                description: "~/.config/crescent"
                AppButton {
                    text: "Open"
                    iconName: "folder-open"
                    onClicked: App.openConfigFolder()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Speech (TTS)"
            subtitle: "Linux espeak-ng / spd-say / piper"

            SettingRow {
                resetKey: "tts_auto_read"
                label: "Auto-read"
                description: "Speak every line · Save before testing"
                AppSwitch {
                    checked: App.settings.values.tts_auto_read
                    onToggled: App.settings.setValue("tts_auto_read", checked)
                }
            }
            SettingRow {
                resetKey: "tts_target"
                label: "Speak text"
                description: "Read the translated line or the original source"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["translation", "source"]
                    displayFor: function(name) { return name === "source" ? "Source" : "Translation" }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.tts_target || "translation"))
                    onActivated: App.settings.setValue("tts_target", model[currentIndex])
                }
            }
            SettingRow {
                resetKey: "tts_engine"
                label: "Engine"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["auto", "espeak-ng", "espeak", "spd-say", "piper"]
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.tts_engine))
                    onActivated: App.settings.setValue("tts_engine", model[currentIndex])
                }
            }
            SettingRow {
                resetKey: "tts_voice"
                label: "Voice"
                description: "espeak voice or piper .onnx path"
                SettingTextField {
                    Layout.preferredWidth: 220
                    configKey: "tts_voice"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Speak test"
                    iconName: "play"
                    onClicked: App.speakText("test")
                }
                AppButton {
                    text: "Stop"
                    variant: "ghost"
                    onClicked: App.stopSpeaking()
                }
                Item { Layout.fillWidth: true }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Anki"
            subtitle: "Requires Anki + AnkiConnect add-on"

            SettingRow {
                resetKey: "anki_host"
                label: "Host"
                SettingTextField {
                    Layout.preferredWidth: 220
                    configKey: "anki_host"
                }
            }
            SettingRow {
                resetKey: "anki_deck"
                label: "Deck"
                SettingTextField {
                    Layout.preferredWidth: 200
                    configKey: "anki_deck"
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
