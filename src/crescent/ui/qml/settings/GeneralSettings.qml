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
            title: "Appearance"
            subtitle: "Catppuccin flavors and accent colors"

            SettingRow {
                label: "Theme"
                description: Colors.flavorLabel(App.settings.defaults["theme"])
                             + " is the default. System follows the desktop."
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "theme"
                    model: Colors.availableFlavors
                    displayFor: function(name) { return Colors.flavorLabel(name) }
                    Accessible.name: "Theme"
                    onSettingActivated: function(val) { App.setTheme(val) }
                }
            }

            SettingRow {
                label: "Accent"
                description: "Selection, focus rings and the live indicator"
                Flow {
                    Layout.preferredWidth: 280
                    spacing: 6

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
                SettingSpinBox {
                    configKey: "live_translation_pt"
                    from: 10; to: 40
                    suffix: " pt"
                    Accessible.name: "Translation size"
                }
            }

            SettingRow {
                resetKey: "live_src_pt"
                label: "Source size"
                description: "Original line above it, in points"
                SettingSpinBox {
                    configKey: "live_src_pt"
                    from: 9; to: 32
                    suffix: " pt"
                    Accessible.name: "Source size"
                }
            }

            SettingRow {
                resetKey: "live_show_source"
                label: "Show source text"
                description: "Original line above the translation"
                SettingSwitch {
                    configKey: "live_show_source"
                    Accessible.name: "Show source text"
                }
            }

            SettingRow {
                resetKey: "live_show_meta"
                label: "Show details line"
                description: "Provider · latency · OCR confidence"
                SettingSwitch {
                    configKey: "live_show_meta"
                    Accessible.name: "Show details line"
                }
            }

            SettingRow {
                resetKey: "live_show_pipeline"
                label: "Show signal chain"
                description: "Capture / OCR / translate latency row"
                SettingSwitch {
                    configKey: "live_show_pipeline"
                    Accessible.name: "Show signal chain"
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
                SettingSwitch {
                    configKey: "start_minimized"
                    Accessible.name: "Start minimized"
                }
            }

            SettingRow {
                resetKey: "close_to_tray"
                label: "Close to tray"
                description: "Closing the window keeps Crescent running in the tray"
                SettingSwitch {
                    configKey: "close_to_tray"
                    Accessible.name: "Close to tray"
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
                description: "Copy results automatically as you translate"
                SettingComboBox {
                    Layout.preferredWidth: 160
                    configKey: "clipboard_auto_output"
                    model: ["off", "translation", "original", "both"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Auto-output to clipboard"
                }
            }

            SettingRow {
                resetKey: "history_autosave"
                label: "History autosave"
                description: "Append every line to history/YYYY-MM-DD.txt"
                SettingSwitch {
                    configKey: "history_autosave"
                    Accessible.name: "History autosave"
                }
            }
            SettingRow {
                resetKey: "network_enabled"
                label: "Local API"
                description: "127.0.0.1:45727 /api/translate + /api/dictionary" + (App.networkRunning ? " · running" : "")
                SettingSwitch {
                    configKey: "network_enabled"
                    Accessible.name: "Local API"
                }
            }

            SettingRow {
                resetKey: "history_limit"
                label: "History limit"
                description: "Lines kept in memory and in history.jsonl"
                SettingSpinBox {
                    configKey: "history_limit"
                    from: 20; to: 10000; stepSize: 20
                    Accessible.name: "History limit"
                }
            }

            SettingRow {
                label: "Config folder"
                description: "Stores config.json, profiles, and history.jsonl"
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
                SettingSwitch {
                    configKey: "tts_auto_read"
                    Accessible.name: "Auto-read"
                }
            }
            SettingRow {
                resetKey: "tts_target"
                label: "Speak text"
                description: "Read the translated line or the original source"
                SettingComboBox {
                    Layout.preferredWidth: 160
                    configKey: "tts_target"
                    fallbackValue: "translation"
                    model: ["translation", "source"]
                    displayFor: function(name) { return name === "source" ? "Source" : "Translation" }
                    Accessible.name: "Speak text"
                }
            }
            SettingRow {
                resetKey: "tts_engine"
                label: "Engine"
                SettingComboBox {
                    Layout.preferredWidth: 160
                    configKey: "tts_engine"
                    model: ["auto", "espeak-ng", "espeak", "spd-say", "piper"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "TTS engine"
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
            SettingRow {
                resetKey: "tts_duck_audio"
                label: "Duck game audio"
                description: "Temporarily lower other PipeWire/PulseAudio streams while speaking"
                SettingSwitch {
                    configKey: "tts_duck_audio"
                    Accessible.name: "Duck game audio"
                }
            }
            SettingRow {
                visible: Boolean(App.settings.values.tts_duck_audio)
                resetKey: "tts_duck_volume"
                label: "Ducked volume"
                description: "Target volume percentage for other apps during TTS"
                SettingSpinBox {
                    configKey: "tts_duck_volume"
                    from: 10; to: 90
                    Accessible.name: "Ducked volume"
                    textFromValue: function(value, locale) { return value + "%" }
                    valueFromText: function(text, locale) {
                        var parsed = parseInt(String(text).replace(/[^\d]/g, ""), 10)
                        return isFinite(parsed) ? parsed : value
                    }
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
