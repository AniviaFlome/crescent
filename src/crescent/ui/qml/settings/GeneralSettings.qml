import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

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
                description: "Mocha is the default. System follows the desktop."
                AppComboBox {
                    Layout.preferredWidth: 180
                    model: Colors.availableFlavors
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
                label: "Translation size"
                description: "Big translated line, in points"
                RowLayout {
                    spacing: 8
                    AppSpinBox {
                        from: 10; to: 48
                        value: App.settings.values.live_translation_pt
                        onValueModified: App.settings.setValue("live_translation_pt", value)
                    }
                    Text {
                        text: "pt"
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                    }
                }
            }

            SettingRow {
                label: "Source size"
                description: "Original line above it, in points"
                RowLayout {
                    spacing: 8
                    AppSpinBox {
                        from: 8; to: 32
                        value: App.settings.values.live_src_pt
                        onValueModified: App.settings.setValue("live_src_pt", value)
                    }
                    Text {
                        text: "pt"
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                    }
                }
            }

            SettingRow {
                label: "Show source text"
                description: "Original line above the translation"
                AppSwitch {
                    checked: App.settings.values.live_show_source
                    onToggled: App.settings.setValue("live_show_source", checked)
                }
            }

            SettingRow {
                label: "Show details line"
                description: "Provider · latency · OCR confidence"
                AppSwitch {
                    checked: App.settings.values.live_show_meta
                    onToggled: App.settings.setValue("live_show_meta", checked)
                }
            }

            SettingRow {
                label: "Show capture preview"
                description: "Screenshot + OCR boxes card"
                AppSwitch {
                    checked: App.settings.values.live_show_preview
                    onToggled: App.settings.setValue("live_show_preview", checked)
                }
            }

            SettingRow {
                label: "Show pipeline"
                description: "Capture / OCR / provider status card"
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
                label: "Start minimized"
                description: "Open in the background"
                AppSwitch {
                    checked: App.settings.values.start_minimized
                    onToggled: App.settings.setValue("start_minimized", checked)
                }
            }

            SettingRow {
                label: "Auto-output to clipboard"
                description: "Luna-style: copy results as you translate"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["off", "translation", "original", "both"]
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.clipboard_auto_output))
                    onActivated: App.settings.setValue("clipboard_auto_output", model[currentIndex])
                }
            }

            SettingRow {
                label: "History autosave"
                description: "Append every line to history/YYYY-MM-DD.txt"
                AppSwitch {
                    checked: App.settings.values.history_autosave
                    onToggled: App.settings.setValue("history_autosave", checked)
                }
            }
            SettingRow {
                label: "Local API"
                description: "127.0.0.1:45727 /api/translate + /api/dictionary"
                AppSwitch {
                    checked: App.settings.values.network_enabled
                    onToggled: { App.settings.setValue("network_enabled", checked); App.setNetworkEnabled(checked) }
                }
            }

            SettingRow {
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
                label: "Auto-read"
                description: "Speak every translation · Save before testing"
                AppSwitch {
                    checked: App.settings.values.tts_auto_read
                    onToggled: App.settings.setValue("tts_auto_read", checked)
                }
            }
            SettingRow {
                label: "Engine"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["auto", "espeak-ng", "espeak", "spd-say", "piper"]
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.tts_engine))
                    onActivated: App.settings.setValue("tts_engine", model[currentIndex])
                }
            }
            SettingRow {
                label: "Voice"
                description: "espeak voice or piper .onnx path"
                AppTextField {
                    Layout.preferredWidth: 220
                    text: App.settings.values.tts_voice
                    onEditingFinished: App.settings.setValue("tts_voice", text)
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
                label: "Host"
                AppTextField {
                    Layout.preferredWidth: 220
                    text: App.settings.values.anki_host
                    onEditingFinished: App.settings.setValue("anki_host", text)
                }
            }
            SettingRow {
                label: "Deck"
                AppTextField {
                    Layout.preferredWidth: 200
                    text: App.settings.values.anki_deck
                    onEditingFinished: App.settings.setValue("anki_deck", text)
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
