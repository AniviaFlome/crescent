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

    function ttsVoiceModel() {
        var eng = String(App.settings.values.tts_engine || "auto")
        var out = [""]
        var voices = App.ttsVoices || []
        for (var i = 0; i < voices.length; i++) {
            var v = voices[i]
            if (!v || !v.id)
                continue
            if (eng !== "auto" && v.engine !== eng)
                continue
            if (out.indexOf(String(v.id)) < 0)
                out.push(String(v.id))
        }
        var current = String(App.settings.values.tts_voice || "")
        if (current !== "" && out.indexOf(current) < 0)
            out.push(current)
        return out
    }

    function ttsVoiceLabel(id) {
        if (!id)
            return qsTr("Default")
        var voices = App.ttsVoices || []
        for (var i = 0; i < voices.length; i++) {
            if (String(voices[i].id) === String(id))
                return String(voices[i].name || id)
        }
        return String(id)
    }

    Component.onCompleted: App.refreshTtsVoices()

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: qsTr("Appearance")
            subtitle: qsTr("Catppuccin flavors and accent colors")

            SettingRow {
                label: qsTr("Theme")
                description: Colors.flavorLabel(App.settings.defaults["theme"])
                             + qsTr(" is the default. System follows the desktop.")
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "theme"
                    model: Colors.availableFlavors
                    displayFor: function(name) { return Colors.flavorLabel(name) }
                    Accessible.name: qsTr("Theme")
                    onSettingActivated: function(val) { App.setTheme(val) }
                }
            }

            SettingRow {
                resetKey: "locale"
                label: qsTr("Language")
                description: qsTr("Interface language. System follows the desktop locale; Save applies it.")
                SettingComboBox {
                    objectName: "localeCombo"
                    Layout.preferredWidth: 180
                    configKey: "locale"
                    model: ["system", "en", "tr"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Language")
                }
            }

            SettingRow {
                label: qsTr("Accent")
                description: qsTr("Selection, focus rings and the live indicator")
                Flow {
                    Layout.preferredWidth: 280
                    spacing: 6

                    Repeater {
                        model: Colors.availableAccents
                        ColorSwatch {
                            swatchColor: Colors.colors[modelData]
                            label: Colors.accentLabel(modelData)
                            selected: App.settings.values.accent === modelData
                            activeFocusOnTab: true
                            Accessible.role: Accessible.RadioButton
                            Accessible.description: selected ? qsTr("Selected accent color") : qsTr("Select accent color")
                            onClicked: App.setAccent(modelData)
                        }
                    }
                }
            }

            SettingRow {
                resetKey: "reduce_motion"
                label: qsTr("Reduce motion")
                description: qsTr("Disable UI transitions and pulsing indicators")
                SettingSwitch {
                    objectName: "reduceMotionSwitch"
                    configKey: "reduce_motion"
                    Accessible.name: qsTr("Reduce motion")
                    Accessible.description: qsTr("Disable UI transitions and pulsing indicators")
                }
            }
        }

        GeneralLiveViewCard {}

        GeneralBehaviorCard {}

        Card {
            Layout.fillWidth: true
            objectName: "dictionaryCard"
            title: qsTr("Dictionary")
            subtitle: qsTr("Offline Japanese dictionary, imported Yomitan dictionaries, and online fallback")

            SettingRow {
                resetKey: "dict_source"
                label: qsTr("Lookup source")
                description: qsTr("Auto uses offline JMdict/Yomitan first, then Jisho online for Japanese/English")
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "dict_source"
                    fallbackValue: "auto"
                    model: ["auto", "offline", "jmdict", "yomitan", "jisho"]
                    displayFor: function(name) {
                        if (name === "offline") return qsTr("Offline only")
                        if (name === "jmdict") return qsTr("JMdict/EDICT")
                        if (name === "yomitan") return qsTr("Yomitan imported")
                        if (name === "jisho") return qsTr("Jisho online")
                        return qsTr("Auto")
                    }
                    Accessible.name: qsTr("Dictionary lookup source")
                }
            }
            SettingRow {
                resetKey: "dict_online_fallback"
                label: qsTr("Online Jisho fallback")
                description: qsTr("Query jisho.org when offline dictionaries have no entry")
                SettingSwitch {
                    configKey: "dict_online_fallback"
                    Accessible.name: qsTr("Online dictionary fallback")
                }
            }
            SettingRow {
                resetKey: "dict_tokenizer"
                label: qsTr("Japanese tokens & furigana")
                description: App.dictTokenizerAvailable
                             ? qsTr("Fugashi tokenizer available; adds reading metadata to rows")
                             : qsTr("Optional fugashi tokenizer not installed; tokens are disabled")
                SettingSwitch {
                    configKey: "dict_tokenizer"
                    Accessible.name: qsTr("Japanese tokenizer and furigana")
                }
            }
            SettingRow {
                resetKey: "dict_jmdict_path"
                label: qsTr("Local dictionary path")
                description: qsTr("Custom EDICT/JMdict file or data directory. Empty uses the XDG data folder.")
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "dict_jmdict_path"
                    placeholderText: qsTr("Empty = default XDG dictionary folder")
                    Accessible.name: qsTr("Local dictionary path")
                }
            }

            DictionaryManagerSection {}
        }

        Card {
            Layout.fillWidth: true
            objectName: "ttsSpeechCard"
            title: qsTr("Speech TTS")
            subtitle: qsTr("Offline espeak-ng / spd-say / Piper · optional online edge-tts")

            SettingRow {
                resetKey: "tts_auto_read"
                label: qsTr("Auto-read")
                description: qsTr("Speak every line · Save before testing")
                SettingSwitch {
                    configKey: "tts_auto_read"
                    Accessible.name: qsTr("Auto-read")
                }
            }
            SettingRow {
                resetKey: "tts_target"
                label: qsTr("Speak text")
                description: qsTr("Read the translated line or the original source")
                SettingComboBox {
                    Layout.preferredWidth: 160
                    configKey: "tts_target"
                    fallbackValue: "translation"
                    model: ["translation", "source"]
                    displayFor: function(name) { return name === "source" ? qsTr("Source") : qsTr("Translation") }
                    Accessible.name: qsTr("Speak text")
                }
            }
            SettingRow {
                resetKey: "tts_engine"
                label: qsTr("Engine")
                description: qsTr("Piper and edge-tts are optional; edge-tts needs network")
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "tts_engine"
                    model: ["auto", "espeak-ng", "espeak", "spd-say", "piper", "edge-tts"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("TTS engine")
                }
            }
            SettingRow {
                resetKey: "tts_rate"
                label: qsTr("Speech rate")
                description: qsTr("Words per minute for eSpeak and Piper; percent for edge-tts")
                SettingSpinBox {
                    objectName: "ttsRateSpin"
                    configKey: "tts_rate"
                    from: 80; to: 300
                    suffix: " wpm"
                    Accessible.name: qsTr("Speech rate")
                }
            }
            SettingRow {
                resetKey: "tts_voice"
                label: qsTr("Voice")
                description: qsTr("eSpeak voice, spd-say voice, Piper .onnx path, or edge-tts voice")
                RowLayout {
                    spacing: 8
                    SettingTextField {
                        Layout.preferredWidth: 220
                        configKey: "tts_voice"
                        Accessible.name: qsTr("TTS voice")
                        Accessible.description: qsTr("eSpeak voice, spd-say voice, Piper ONNX path, or edge-tts voice")
                    }
                    AppButton {
                        objectName: "ttsRefreshVoicesButton"
                        text: qsTr("Refresh")
                        iconName: "refresh-cw"
                        variant: "ghost"
                        compact: true
                        onClicked: App.refreshTtsVoices()
                    }
                }
            }
            SettingRow {
                label: qsTr("Detected voices")
                description: qsTr("Discovered for the selected engine")
                RowLayout {
                    spacing: 8
                    SettingComboBox {
                        objectName: "ttsVoiceCombo"
                        Layout.preferredWidth: 260
                        configKey: "tts_voice"
                        firstItemIsEmpty: true
                        model: root.ttsVoiceModel()
                        displayFor: function(id) { return root.ttsVoiceLabel(id) }
                        Accessible.name: qsTr("Detected voice")
                    }
                    Badge {
                        text: (App.ttsVoices || []).length + qsTr(" found")
                        tone: (App.ttsVoices || []).length > 0 ? "success" : "muted"
                    }
                }
            }
            Text {
                objectName: "ttsEngineStatusText"
                visible: App.ttsStatusSummary !== ""
                Layout.fillWidth: true
                text: App.ttsStatusSummary
                textFormat: Text.PlainText
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }
            Text {
                objectName: "ttsErrorText"
                visible: App.ttsError !== ""
                Layout.fillWidth: true
                text: App.ttsError
                textFormat: Text.PlainText
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }
            TtsPlaybackControls {}
        }

        Card {
            Layout.fillWidth: true
            objectName: "piperManagerCard"
            title: qsTr("Piper voice models")
            subtitle: qsTr("Download, import, or remove local Piper .onnx voices in the XDG data folder")

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Badge {
                    text: App.piperVoices.length + qsTr(" installed")
                    tone: App.piperVoices.length > 0 ? "success" : "muted"
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: App.piperManagedDir
                    textFormat: Text.PlainText
                    color: Colors.colors.textMuted
                    font.family: Colors.monoFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    elide: Text.ElideMiddle
                }
                AppButton {
                    objectName: "piperRefreshButton"
                    text: qsTr("Refresh")
                    iconName: "refresh-cw"
                    variant: "ghost"
                    compact: true
                    enabled: !App.piperBusy
                    onClicked: App.refreshPiperVoices()
                }
            }

            Text {
                visible: App.piperVoices.length === 0
                Layout.fillWidth: true
                text: qsTr("No Piper voices found. Download a voice id or import a local .onnx model.")
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }

            Repeater {
                model: App.piperVoices
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 8
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 1
                        Text {
                            Layout.fillWidth: true
                            text: modelData.name || modelData.id || ""
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            elide: Text.ElideRight
                        }
                        Text {
                            Layout.fillWidth: true
                            text: (modelData.language || "")
                                  + (modelData.metadata && modelData.metadata.managed
                                     ? qsTr(" · managed") : qsTr(" · custom"))
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            elide: Text.ElideRight
                        }
                    }
                    AppButton {
                        objectName: "piperRemoveButton-"
                                   + (modelData.metadata && modelData.metadata.voice_id
                                      ? modelData.metadata.voice_id
                                      : (modelData.name || modelData.id || ""))
                        text: qsTr("Remove")
                        variant: "ghostDanger"
                        compact: true
                        enabled: !App.piperBusy && modelData.metadata
                                 && modelData.metadata.managed
                        onClicked: App.removePiperVoice(modelData.id)
                    }
                }
            }

            PiperOperationStatus {}

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppTextField {
                    id: piperDownloadField
                    Layout.fillWidth: true
                    placeholderText: qsTr("Voice id or .onnx URL, e.g. en_US-lessac-medium")
                    Accessible.name: qsTr("Piper voice id or URL")
                }
                AppButton {
                    objectName: "piperDownloadButton"
                    text: App.piperBusy && App.piperOperation === "download"
                          ? qsTr("Downloading…") : qsTr("Download")
                    iconName: "download"
                    variant: "secondary"
                    compact: true
                    loading: App.piperBusy && App.piperOperation === "download"
                    enabled: !App.piperBusy && piperDownloadField.text.trim() !== ""
                    onClicked: App.downloadPiperVoice(piperDownloadField.text.trim())
                }
                AppButton {
                    objectName: "piperCancelButton"
                    visible: App.piperBusy
                    text: qsTr("Cancel")
                    variant: "ghost"
                    compact: true
                    onClicked: App.cancelPiperOperation()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppTextField {
                    id: piperImportField
                    Layout.fillWidth: true
                    placeholderText: qsTr("Local .onnx path to import")
                    Accessible.name: qsTr("Piper import path")
                }
                AppButton {
                    objectName: "piperImportButton"
                    text: App.piperBusy && App.piperOperation === "import"
                          ? qsTr("Importing…") : qsTr("Import")
                    iconName: "upload"
                    variant: "secondary"
                    compact: true
                    loading: App.piperBusy && App.piperOperation === "import"
                    enabled: !App.piperBusy && piperImportField.text.trim() !== ""
                    onClicked: App.importPiperVoice(piperImportField.text.trim())
                }
            }
        }

        Card {
            Layout.fillWidth: true
            objectName: "ankiCard"
            title: qsTr("Anki")
            subtitle: qsTr("Requires Anki + AnkiConnect add-on")

            SettingRow {
                resetKey: "anki_host"
                label: qsTr("Host")
                description: qsTr("AnkiConnect URL")
                SettingTextField {
                    Layout.preferredWidth: 220
                    configKey: "anki_host"
                    trimmed: true
                    Accessible.name: qsTr("Anki host")
                }
            }
            SettingRow {
                resetKey: "anki_deck"
                label: qsTr("Deck")
                description: qsTr("Target deck in Anki")
                SettingTextField {
                    Layout.preferredWidth: 200
                    configKey: "anki_deck"
                    trimmed: true
                    Accessible.name: qsTr("Anki deck")
                }
            }
            SettingRow {
                resetKey: "anki_model"
                label: qsTr("Note type")
                description: qsTr("Anki note type name")
                SettingTextField {
                    Layout.preferredWidth: 200
                    configKey: "anki_model"
                    trimmed: true
                    Accessible.name: qsTr("Anki note type")
                }
            }
            AnkiNoteOptionsSection {}
        }

        Item { Layout.preferredHeight: 1 }
    }
}
