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
            title: qsTr("OCR engine")
            subtitle: qsTr("RapidOCR is the primary engine; MangaOCR is a Japanese fallback")

            SettingRow {
                resetKey: "ocr_engine"
                label: qsTr("Engine")
                description: qsTr("Auto uses RapidOCR and falls back to MangaOCR when it finds nothing. Online engines (ocrspace, gvision) send captures over the network — pair them with manual OCR or a slow interval, not the fast poll loop (OCR.space free tier allows 500/day)")
                SettingComboBox {
                    Layout.preferredWidth: 160
                    configKey: "ocr_engine"
                    model: ["auto", "rapid", "manga", "tesseract", "ocrspace", "gvision"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("OCR engine")
                }
            }
            SettingRow {
                visible: App.settings.values.ocr_engine === "ocrspace"
                resetKey: "ocrspace_api_key"
                label: qsTr("OCR.space API key")
                description: App.secretsEncrypted
                             ? qsTr("Free key at ocr.space; encrypted at rest")
                             : qsTr("Free key at ocr.space; stored in config.json")
                SecretField {
                    fieldWidth: 240
                    configKey: "ocrspace_api_key"
                    label: qsTr("OCR.space API key")
                }
            }
            SettingRow {
                visible: App.settings.values.ocr_engine === "gvision"
                resetKey: "gvision_api_key"
                label: qsTr("Google Cloud Vision key")
                description: App.secretsEncrypted
                             ? qsTr("Cloud Vision enabled; encrypted at rest")
                             : qsTr("Cloud Vision enabled; stored in config.json")
                SecretField {
                    fieldWidth: 240
                    configKey: "gvision_api_key"
                    label: qsTr("Google Cloud Vision key")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Availability")

            Repeater {
                model: App.capabilities

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    visible: modelData.name === "RapidOCR" || modelData.name === "MangaOCR" || modelData.name === "Tesseract"

                    StatusDot { state: modelData.ok ? "ok" : "down" }
                    Text {
                        text: modelData.name
                        color: Colors.colors.textPrimary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontSmall
                        Layout.preferredWidth: 130
                        wrapMode: Text.Wrap
                    }
                    Text {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        wrapMode: Text.WrapAnywhere
                        text: modelData.detail
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                    }
                }
            }

            Text {
                visible: !App.ocrAvailable
                text: qsTr("No OCR engine is installed.")
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Speed")
            subtitle: qsTr("Classifier off and change-gating keep CPU usage low")

            SettingRow {
                resetKey: "ocr_cls_enabled"
                label: qsTr("Direction classifier")
                description: qsTr("Slow; only enable for vertical or rotated text")
                SettingSwitch {
                    configKey: "ocr_cls_enabled"
                    Accessible.name: qsTr("Direction classifier")
                }
            }
            SettingRow {
                resetKey: "ocr_use_cuda"
                label: qsTr("GPU inference (CUDA)")
                description: qsTr("Uses CUDA for RapidOCR and MangaOCR; falls back to CPU automatically when unavailable")
                SettingSwitch {
                    configKey: "ocr_use_cuda"
                    Accessible.name: qsTr("GPU inference (CUDA)")
                }
            }
            SettingRow {
                resetKey: "ocr_rec_model"
                label: qsTr("Recognition model")
                description: qsTr("Auto picks by source language: v5 multilingual for Japanese/Chinese (reads kana the bundled model drops), korean for Korean (no other model in the family reads hangul), english keeps word spaces. v6-small / v6-medium / v5-server are high-precision tiers; or set a custom .onnx path")
                AppComboBox {
                    id: recModelCombo
                    Layout.preferredWidth: 240
                    Accessible.name: qsTr("Recognition model")
                    property bool customActive: false
                    readonly property var keys: ["", "v5", "v5-server", "v6-small",
                        "v6-medium", "english", "korean", "bundled", "__custom"]
                    model: ["Auto (by source language)", "V5 multilingual (mobile)",
                        "V5 server (precision, ~2x slower)", "V6 small (fast, precise)",
                        "V6 medium (highest precision)", "English (word spaces)",
                        "Korean (Hangul)", "Bundled (default Chinese)", "Custom .onnx path…"]
                    function syncFromSettings() {
                        var v = String(App.settings.values.ocr_rec_model || "")
                        var idx = keys.indexOf(v)
                        if (idx >= 0 && keys[idx] !== "__custom") {
                            if (!customActive || !recModelCustom.activeFocus) {
                                customActive = false
                                currentIndex = idx
                            }
                        } else {
                            customActive = true
                            currentIndex = keys.length - 1
                        }
                    }
                    Component.onCompleted: syncFromSettings()
                    Connections {
                        target: App.settings
                        function onValuesChanged() { recModelCombo.syncFromSettings() }
                    }
                    onActivated: function(idx) {
                        if (keys[idx] === "__custom") {
                            customActive = true
                            if (keys.indexOf(String(App.settings.values.ocr_rec_model || "")) >= 0)
                                App.settings.setValue("ocr_rec_model", "")
                            recModelCustom.forceActiveFocus()
                            return
                        }
                        customActive = false
                        App.settings.setValue("ocr_rec_model", keys[idx])
                    }
                }
            }
            SettingTextField {
                id: recModelCustom
                visible: recModelCombo.customActive
                Layout.fillWidth: true
                configKey: "ocr_rec_model"
                placeholderText: qsTr("Full path to a custom .onnx rec model")
                Accessible.name: qsTr("Custom ONNX recognition model path")
            }
            SettingRow {
                resetKey: "ocr_color_mode"
                label: qsTr("Color filter")
                description: qsTr("Grayscale suits most games; Preserve color helps colored dialogue text; Bright text isolates light outlined text on translucent boxes")
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "ocr_color_mode"
                    fallbackValue: "gray"
                    model: ["gray", "color", "bright"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Color filter")
                }
            }
            SettingRow {
                resetKey: "ocr_vertical_text"
                label: qsTr("Vertical text (RTL)")
                description: qsTr("Sort columns right-to-left for vertical Japanese textboxes")
                SettingSwitch {
                    configKey: "ocr_vertical_text"
                    Accessible.name: qsTr("Vertical text (RTL)")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Text cleanup")
            subtitle: qsTr("Runs after OCR and before translation")

            SettingRow {
                resetKey: "tp_remove_controls"
                label: qsTr("Strip control characters")
                SettingSwitch { configKey: "tp_remove_controls"; Accessible.name: qsTr("Strip control characters") }
            }
            SettingRow {
                resetKey: "tp_normalize_unicode"
                label: qsTr("Normalize Unicode (NFKC)")
                description: qsTr("Normalizes full-width Latin and collapses extra spaces")
                SettingSwitch { configKey: "tp_normalize_unicode"; Accessible.name: qsTr("Normalize Unicode") }
            }
            SettingRow {
                resetKey: "tp_strip_html"
                label: qsTr("Strip HTML/markup tags")
                SettingSwitch { configKey: "tp_strip_html"; Accessible.name: qsTr("Strip HTML tags") }
            }
            SettingRow {
                resetKey: "tp_strip_braces"
                label: qsTr("Strip furigana braces")
                description: qsTr("Keeps base kanji from {漢字/かんじ}")
                SettingSwitch { configKey: "tp_strip_braces"; Accessible.name: qsTr("Strip furigana braces") }
            }
            SettingRow {
                resetKey: "tp_collapse_newlines"
                label: qsTr("Join line breaks")
                SettingSwitch { configKey: "tp_collapse_newlines"; Accessible.name: qsTr("Join line breaks") }
            }
            SettingRow {
                resetKey: "tp_dedup"
                label: qsTr("Deduplicate repeated streams")
                description: qsTr("Collapses repeated substrings (keeps numbers like 1000 and ellipses intact)")
                SettingSwitch { configKey: "tp_dedup"; Accessible.name: qsTr("Deduplicate repeated streams") }
            }
            Text {
                text: qsTr("Pre-translation replace rules (one 'find => replace' per line, prefix 're:' for regex)")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            AppTextArea {
                id: replaceRulesField
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(76, contentHeight + topPadding + bottomPadding)
                placeholderText: qsTr("e.g.  l'm => I'm")
                Accessible.name: qsTr("Pre-translation replace rules")
                Accessible.description: qsTr("One find and replace rule per line; prefix re: for regular expressions")
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontSmall
                Component.onCompleted: syncText(App.settings.values.replace_rules_text || "", true)
                Connections {
                    target: App.settings
                    function onValuesChanged() {
                        replaceRulesField.syncText(App.settings.values.replace_rules_text || "", false)
                    }
                }
                onTextChanged: {
                    if (activeFocus && text !== (App.settings.values.replace_rules_text || ""))
                        App.settings.setValue("replace_rules_text", text)
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
