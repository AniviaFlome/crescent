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
            title: "OCR engine"
            subtitle: "RapidOCR is the primary engine; MangaOCR is a Japanese fallback"

            SettingRow {
                resetKey: "ocr_engine"
                label: "Engine"
                description: "Auto uses RapidOCR and falls back to MangaOCR when it finds nothing. Online engines (ocrspace, gvision) send captures over the network — pair them with manual OCR or a slow interval, not the fast poll loop (OCR.space free tier allows 500/day)"
                SettingComboBox {
                    Layout.preferredWidth: 160
                    configKey: "ocr_engine"
                    model: ["auto", "rapid", "manga", "tesseract", "ocrspace", "gvision"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "OCR engine"
                }
            }
            SettingRow {
                visible: App.settings.values.ocr_engine === "ocrspace"
                resetKey: "ocrspace_api_key"
                label: "OCR.space API key"
                description: App.secretsEncrypted
                             ? "Free key at ocr.space; encrypted at rest"
                             : "Free key at ocr.space; stored in config.json"
                SecretField {
                    fieldWidth: 240
                    configKey: "ocrspace_api_key"
                    label: "OCR.space API key"
                }
            }
            SettingRow {
                visible: App.settings.values.ocr_engine === "gvision"
                resetKey: "gvision_api_key"
                label: "Google Cloud Vision key"
                description: App.secretsEncrypted
                             ? "Cloud Vision enabled; encrypted at rest"
                             : "Cloud Vision enabled; stored in config.json"
                SecretField {
                    fieldWidth: 240
                    configKey: "gvision_api_key"
                    label: "Google Cloud Vision key"
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Availability"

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
                text: "No OCR engine is installed."
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Speed"
            subtitle: "Classifier off and change-gating keep CPU usage low"

            SettingRow {
                resetKey: "ocr_cls_enabled"
                label: "Direction classifier"
                description: "Slow; only enable for vertical or rotated text"
                SettingSwitch {
                    configKey: "ocr_cls_enabled"
                    Accessible.name: "Direction classifier"
                }
            }
            SettingRow {
                resetKey: "ocr_use_cuda"
                label: "GPU inference (CUDA)"
                description: "Uses CUDA for RapidOCR and MangaOCR; falls back to CPU automatically when unavailable"
                SettingSwitch {
                    configKey: "ocr_use_cuda"
                    Accessible.name: "GPU inference (CUDA)"
                }
            }
            SettingRow {
                resetKey: "ocr_rec_model"
                label: "Recognition model"
                description: "Auto picks by source language: v5 multilingual for Japanese/Chinese (reads kana the bundled model drops), korean for Korean (no other model in the family reads hangul), english keeps word spaces. v6-small / v6-medium / v5-server are high-precision tiers; or set a custom .onnx path"
                AppComboBox {
                    id: recModelCombo
                    Layout.preferredWidth: 240
                    Accessible.name: "Recognition model"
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
                placeholderText: "Full path to a custom .onnx rec model"
                Accessible.name: "Custom ONNX recognition model path"
            }
            SettingRow {
                resetKey: "ocr_color_mode"
                label: "Color filter"
                description: "Grayscale suits most games; Preserve color helps colored dialogue text; Bright text isolates light outlined text on translucent boxes"
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "ocr_color_mode"
                    fallbackValue: "gray"
                    model: ["gray", "color", "bright"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Color filter"
                }
            }
            SettingRow {
                resetKey: "ocr_vertical_text"
                label: "Vertical text (RTL)"
                description: "Sort columns right-to-left for vertical Japanese textboxes"
                SettingSwitch {
                    configKey: "ocr_vertical_text"
                    Accessible.name: "Vertical text (RTL)"
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Text cleanup"
            subtitle: "Runs after OCR and before translation"

            SettingRow {
                resetKey: "tp_remove_controls"
                label: "Strip control characters"
                SettingSwitch { configKey: "tp_remove_controls"; Accessible.name: "Strip control characters" }
            }
            SettingRow {
                resetKey: "tp_normalize_unicode"
                label: "Normalize Unicode (NFKC)"
                description: "Normalizes full-width Latin and collapses extra spaces"
                SettingSwitch { configKey: "tp_normalize_unicode"; Accessible.name: "Normalize Unicode" }
            }
            SettingRow {
                resetKey: "tp_strip_html"
                label: "Strip HTML/markup tags"
                SettingSwitch { configKey: "tp_strip_html"; Accessible.name: "Strip HTML tags" }
            }
            SettingRow {
                resetKey: "tp_strip_braces"
                label: "Strip furigana braces"
                description: "Keeps base kanji from {漢字/かんじ}"
                SettingSwitch { configKey: "tp_strip_braces"; Accessible.name: "Strip furigana braces" }
            }
            SettingRow {
                resetKey: "tp_collapse_newlines"
                label: "Join line breaks"
                SettingSwitch { configKey: "tp_collapse_newlines"; Accessible.name: "Join line breaks" }
            }
            SettingRow {
                resetKey: "tp_dedup"
                label: "Deduplicate repeated streams"
                description: "Collapses repeated substrings (keeps numbers like 1000 and ellipses intact)"
                SettingSwitch { configKey: "tp_dedup"; Accessible.name: "Deduplicate repeated streams" }
            }
            Text {
                text: "Pre-translation replace rules (one 'find => replace' per line, prefix 're:' for regex)"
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
                placeholderText: "e.g.  l'm => I'm"
                Accessible.name: "Pre-translation replace rules"
                Accessible.description: "One find and replace rule per line; prefix re: for regular expressions"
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
