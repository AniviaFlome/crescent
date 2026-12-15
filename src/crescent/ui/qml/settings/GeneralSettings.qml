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
            return "Default"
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
                            activeFocusOnTab: true
                            Accessible.role: Accessible.RadioButton
                            Accessible.description: selected ? "Selected accent color" : "Select accent color"
                            onClicked: App.setAccent(modelData)
                        }
                    }
                }
            }

            SettingRow {
                resetKey: "reduce_motion"
                label: "Reduce motion"
                description: "Disable UI transitions and pulsing indicators"
                SettingSwitch {
                    objectName: "reduceMotionSwitch"
                    configKey: "reduce_motion"
                    Accessible.name: "Reduce motion"
                    Accessible.description: "Disable UI transitions and pulsing indicators"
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
            objectName: "dictionaryCard"
            title: "Dictionary"
            subtitle: "Offline Japanese dictionary, imported Yomitan dictionaries, and online fallback"

            SettingRow {
                resetKey: "dict_source"
                label: "Lookup source"
                description: "Auto uses offline JMdict/Yomitan first, then Jisho online for Japanese/English"
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "dict_source"
                    fallbackValue: "auto"
                    model: ["auto", "offline", "jmdict", "yomitan", "jisho"]
                    displayFor: function(name) {
                        if (name === "offline") return "Offline only"
                        if (name === "jmdict") return "JMdict/EDICT"
                        if (name === "yomitan") return "Yomitan imported"
                        if (name === "jisho") return "Jisho (online)"
                        return "Auto"
                    }
                    Accessible.name: "Dictionary lookup source"
                }
            }
            SettingRow {
                resetKey: "dict_online_fallback"
                label: "Online Jisho fallback"
                description: "Query jisho.org when offline dictionaries have no entry"
                SettingSwitch {
                    configKey: "dict_online_fallback"
                    Accessible.name: "Online dictionary fallback"
                }
            }
            SettingRow {
                resetKey: "dict_tokenizer"
                label: "Japanese tokens & furigana"
                description: App.dictTokenizerAvailable
                             ? "Fugashi tokenizer available; adds reading metadata to rows"
                             : "Optional fugashi tokenizer not installed; tokens are disabled"
                SettingSwitch {
                    configKey: "dict_tokenizer"
                    Accessible.name: "Japanese tokenizer and furigana"
                }
            }
            SettingRow {
                resetKey: "dict_jmdict_path"
                label: "Local dictionary path"
                description: "Optional custom EDICT/JMdict file or data directory (empty uses the XDG data folder)"
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "dict_jmdict_path"
                    placeholderText: "Empty = default XDG dictionary folder"
                    Accessible.name: "Local dictionary path"
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 1
                color: Colors.colors.divider
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Badge {
                    text: App.dictJmdictAvailable ? "JMdict ready" : "JMdict missing"
                    tone: App.dictJmdictAvailable ? "success" : "muted"
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: App.dictJmdictDetail
                    textFormat: Text.PlainText
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    elide: Text.ElideMiddle
                }
                AppButton {
                    text: "Refresh"
                    iconName: "refresh-cw"
                    variant: "ghost"
                    compact: true
                    enabled: !App.dictBusy
                    onClicked: App.refreshDictStatus()
                }
                AppButton {
                    objectName: "dictDownloadButton"
                    text: App.dictBusy && App.dictOperation === "download" ? "Downloading…"
                          : (App.dictJmdictAvailable ? "Update" : "Download")
                    iconName: "download"
                    variant: "secondary"
                    compact: true
                    loading: App.dictBusy && (App.dictOperation === "download"
                                              || App.dictOperation === "update")
                    enabled: !App.dictBusy
                    onClicked: App.dictJmdictAvailable ? App.updateJmdict()
                                                       : App.downloadJmdict()
                }
            }

            Text {
                objectName: "dictErrorText"
                visible: App.dictError !== ""
                Layout.fillWidth: true
                text: App.dictError
                textFormat: Text.PlainText
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                visible: App.yomitanDictionaries.length > 0
                Text {
                    text: "Imported Yomitan dictionaries"
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                }
                Repeater {
                    model: App.yomitanDictionaries
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 8
                        Text {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: (modelData.title || modelData.name || modelData.id || "")
                                  + " · " + (modelData.entries || 0) + " entries"
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            elide: Text.ElideRight
                        }
                        AppButton {
                            text: "Remove"
                            variant: "ghostDanger"
                            compact: true
                            enabled: !App.dictBusy
                            onClicked: App.removeYomitan(modelData.id || modelData.title || "")
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: App.yomitanDictionaries.length === 0
                          ? "No Yomitan dictionaries imported yet."
                          : App.yomitanDictionaries.length + " imported dictionary file(s)"
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    wrapMode: Text.Wrap
                }
                AppButton {
                    objectName: "dictImportButton"
                    text: App.dictBusy && App.dictOperation === "import"
                          ? "Importing…" : "Import Yomitan ZIP…"
                    iconName: "upload"
                    variant: "secondary"
                    compact: true
                    loading: App.dictBusy && App.dictOperation === "import"
                    enabled: !App.dictBusy
                    onClicked: App.importYomitanDialog()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            objectName: "ttsSpeechCard"
            title: "Speech (TTS)"
            subtitle: "Offline espeak-ng / spd-say / Piper · optional online edge-tts"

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
                description: "Piper and edge-tts are optional; edge-tts needs network"
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "tts_engine"
                    model: ["auto", "espeak-ng", "espeak", "spd-say", "piper", "edge-tts"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "TTS engine"
                }
            }
            SettingRow {
                resetKey: "tts_rate"
                label: "Speech rate"
                description: "Words per minute (eSpeak / Piper · edge-tts percent)"
                SettingSpinBox {
                    objectName: "ttsRateSpin"
                    configKey: "tts_rate"
                    from: 80; to: 300
                    suffix: " wpm"
                    Accessible.name: "Speech rate"
                }
            }
            SettingRow {
                resetKey: "tts_voice"
                label: "Voice"
                description: "eSpeak voice, spd-say voice, Piper .onnx path, or edge-tts voice"
                RowLayout {
                    spacing: 8
                    SettingTextField {
                        Layout.preferredWidth: 220
                        configKey: "tts_voice"
                        Accessible.name: "TTS voice"
                        Accessible.description: "eSpeak voice, spd-say voice, Piper ONNX path, or edge-tts voice"
                    }
                    AppButton {
                        objectName: "ttsRefreshVoicesButton"
                        text: "Refresh"
                        iconName: "refresh-cw"
                        variant: "ghost"
                        compact: true
                        onClicked: App.refreshTtsVoices()
                    }
                }
            }
            SettingRow {
                label: "Detected voices"
                description: "Discovered for the selected engine"
                RowLayout {
                    spacing: 8
                    SettingComboBox {
                        objectName: "ttsVoiceCombo"
                        Layout.preferredWidth: 260
                        configKey: "tts_voice"
                        firstItemIsEmpty: true
                        model: root.ttsVoiceModel()
                        displayFor: function(id) { return root.ttsVoiceLabel(id) }
                        Accessible.name: "Detected voice"
                    }
                    Badge {
                        text: (App.ttsVoices || []).length + " found"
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
                    objectName: "ttsSpeakTestButton"
                    text: App.ttsSpeaking ? "Speaking…" : "Speak test"
                    iconName: "play"
                    loading: App.ttsSpeaking
                    onClicked: App.speakText("test")
                }
                AppButton {
                    objectName: "ttsStopButton"
                    text: "Stop"
                    variant: "ghost"
                    onClicked: App.stopSpeaking()
                }
                Item { Layout.fillWidth: true }
            }
        }

        Card {
            Layout.fillWidth: true
            objectName: "piperManagerCard"
            title: "Piper voice models"
            subtitle: "Download, import, or remove local Piper .onnx voices (XDG data folder)"

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Badge {
                    text: App.piperVoices.length + " installed"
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
                    text: "Refresh"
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
                text: "No Piper voices found. Download a voice id or import a local .onnx model."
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
                                     ? " · managed" : " · custom")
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
                        text: "Remove"
                        variant: "ghostDanger"
                        compact: true
                        enabled: !App.piperBusy && modelData.metadata
                                 && modelData.metadata.managed
                        onClicked: App.removePiperVoice(modelData.id)
                    }
                }
            }

            Rectangle {
                visible: App.piperBusy
                Layout.fillWidth: true
                implicitHeight: 4
                radius: 2
                color: Colors.colors.surface0
                Rectangle {
                    width: parent.width * Math.max(0, Math.min(1, App.piperProgress))
                    height: parent.height
                    radius: parent.radius
                    color: Colors.colors.accent
                }
            }

            Text {
                visible: App.piperBusy && App.piperStage !== ""
                Layout.fillWidth: true
                text: App.piperStage
                textFormat: Text.PlainText
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }

            Text {
                objectName: "piperErrorText"
                visible: App.piperError !== ""
                Layout.fillWidth: true
                text: App.piperError
                textFormat: Text.PlainText
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppTextField {
                    id: piperDownloadField
                    Layout.fillWidth: true
                    placeholderText: "Voice id or .onnx URL (e.g. en_US-lessac-medium)"
                    Accessible.name: "Piper voice id or URL"
                }
                AppButton {
                    objectName: "piperDownloadButton"
                    text: App.piperBusy && App.piperOperation === "download"
                          ? "Downloading…" : "Download"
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
                    text: "Cancel"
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
                    placeholderText: "Local .onnx path to import"
                    Accessible.name: "Piper import path"
                }
                AppButton {
                    objectName: "piperImportButton"
                    text: App.piperBusy && App.piperOperation === "import"
                          ? "Importing…" : "Import"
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
            title: "Anki"
            subtitle: "Requires Anki + AnkiConnect add-on"

            SettingRow {
                resetKey: "anki_host"
                label: "Host"
                description: "AnkiConnect URL"
                SettingTextField {
                    Layout.preferredWidth: 220
                    configKey: "anki_host"
                    trimmed: true
                    Accessible.name: "Anki host"
                }
            }
            SettingRow {
                resetKey: "anki_deck"
                label: "Deck"
                description: "Target deck in Anki"
                SettingTextField {
                    Layout.preferredWidth: 200
                    configKey: "anki_deck"
                    trimmed: true
                    Accessible.name: "Anki deck"
                }
            }
            SettingRow {
                resetKey: "anki_model"
                label: "Note type"
                description: "Anki note type (model) name"
                SettingTextField {
                    Layout.preferredWidth: 200
                    configKey: "anki_model"
                    trimmed: true
                    Accessible.name: "Anki note type"
                }
            }
            SettingRow {
                resetKey: "anki_front_field"
                label: "Front field"
                description: "Field that receives the source line"
                SettingTextField {
                    Layout.preferredWidth: 180
                    configKey: "anki_front_field"
                    trimmed: true
                    Accessible.name: "Anki front field"
                }
            }
            SettingRow {
                resetKey: "anki_back_field"
                label: "Back field"
                description: "Field that receives the translation"
                SettingTextField {
                    Layout.preferredWidth: 180
                    configKey: "anki_back_field"
                    trimmed: true
                    Accessible.name: "Anki back field"
                }
            }
            SettingRow {
                resetKey: "anki_tags"
                label: "Tags"
                description: "Comma-separated tags applied to new notes"
                AppTextField {
                    id: ankiTagsField
                    Layout.preferredWidth: 220
                    placeholderText: "crescent, game"
                    Accessible.name: "Anki tags"
                    function syncTags() {
                        if (activeFocus)
                            return
                        var raw = App.settings.values.anki_tags || []
                        var next = raw instanceof Array ? raw.join(", ") : String(raw)
                        if (text !== next)
                            text = next
                    }
                    Component.onCompleted: syncTags()
                    Connections {
                        target: App.settings
                        function onValuesChanged() { ankiTagsField.syncTags() }
                    }
                    onTextEdited: {
                        var parts = text.split(",")
                        var tags = []
                        for (var i = 0; i < parts.length; i++) {
                            var clean = String(parts[i]).trim()
                            if (clean !== "" && tags.indexOf(clean) < 0)
                                tags.push(clean)
                        }
                        App.settings.setValue("anki_tags", tags)
                    }
                }
            }
            SettingRow {
                resetKey: "anki_context_enabled"
                label: "Include context"
                description: "Add surrounding lines and/or the source sentence to an extra field"
                SettingSwitch {
                    configKey: "anki_context_enabled"
                    Accessible.name: "Include context"
                }
            }
            SettingRow {
                visible: Boolean(App.settings.values.anki_context_enabled)
                resetKey: "anki_context_content"
                label: "Context content"
                description: "What the extra field receives"
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "anki_context_content"
                    model: ["both", "context", "sentence"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Context content"
                }
            }
            SettingRow {
                visible: Boolean(App.settings.values.anki_context_enabled)
                resetKey: "anki_context_field"
                label: "Context field"
                description: "Note type field that receives the context"
                SettingTextField {
                    Layout.preferredWidth: 180
                    configKey: "anki_context_field"
                    trimmed: true
                    Accessible.name: "Anki context field"
                }
            }
            SettingRow {
                resetKey: "anki_duplicate_policy"
                label: "Duplicates"
                description: "Prevent matches existing notes in the deck; Allow lets Anki create duplicates"
                SettingComboBox {
                    Layout.preferredWidth: 190
                    configKey: "anki_duplicate_policy"
                    model: ["prevent", "allow"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Duplicate policy"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    objectName: "ankiTestButton"
                    text: App.ankiTestBusy ? "Testing…" : "Test connection & note type"
                    iconName: "refresh-cw"
                    loading: App.ankiTestBusy
                    enabled: !App.ankiTestBusy
                    onClicked: App.testAnkiConnection()
                }
                Item { Layout.fillWidth: true }
            }
            Text {
                objectName: "ankiTestStatusText"
                visible: App.ankiTestStatus !== ""
                Layout.fillWidth: true
                text: App.ankiTestStatus
                textFormat: Text.PlainText
                color: App.ankiTestOk ? Colors.colors.success : Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
