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
            title: "OCR engine"
            subtitle: "RapidOCR is the primary engine; MangaOCR is a Japanese fallback"

            SettingRow {
                resetKey: "ocr_engine"
                label: "Engine"
                description: "Auto uses RapidOCR and falls back to MangaOCR when it finds nothing. Online engines (ocrspace, gvision) send captures over the network — pair them with manual OCR or a slow interval, not the fast poll loop (OCR.space free tier allows 500/day)"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["auto", "rapid", "manga", "tesseract", "ocrspace", "gvision"]
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.ocr_engine))
                    onActivated: App.settings.setValue("ocr_engine", model[currentIndex])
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
                text: "No OCR engine is installed. Run: pip install -e '.[ocr]'"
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
                AppSwitch {
                    checked: App.settings.values.ocr_cls_enabled
                    onToggled: App.settings.setValue("ocr_cls_enabled", checked)
                }
            }
            SettingRow {
                resetKey: "ocr_use_cuda"
                label: "GPU inference (CUDA)"
                description: "Needs onnxruntime-gpu and an NVIDIA GPU; turns itself off automatically when the CUDA provider is missing, so a CPU-only setup never breaks"
                AppSwitch {
                    checked: App.settings.values.ocr_use_cuda
                    onToggled: App.settings.setValue("ocr_use_cuda", checked)
                }
            }
            SettingRow {
                resetKey: "ocr_rec_model"
                label: "Recognition model"
                description: "Auto picks by source language: v5 multilingual for Japanese/Chinese (reads kana the bundled model drops), korean for Korean (no other model in the family reads hangul), english keeps word spaces. v6-small / v6-medium / v5-server are high-precision tiers; or set a custom .onnx path"
                AppComboBox {
                    id: recModelCombo
                    Layout.preferredWidth: 240
                    readonly property var keys: ["", "v5", "v5-server", "v6-small",
                        "v6-medium", "english", "korean", "bundled", "__custom"]
                    model: ["Auto (by source language)", "v5 multilingual (mobile)",
                        "v5 server (precision, ~2x slower)", "v6 small (fast, precise)",
                        "v6 medium (highest precision)", "english (word spaces)",
                        "korean (hangul)", "bundled (default ch)", "Custom .onnx path…"]
                    currentIndex: {
                        var i = keys.indexOf(App.settings.values.ocr_rec_model)
                        return i >= 0 ? i : keys.length - 1
                    }
                    onActivated: {
                        if (keys[index] === "__custom") {
                            recModelCustom.forceActiveFocus()
                            return
                        }
                        App.settings.setValue("ocr_rec_model", keys[index])
                    }
                }
                SettingTextField {
                    id: recModelCustom
                    visible: recModelCombo.currentIndex === recModelCombo.keys.length - 1
                    Layout.fillWidth: true
                    Layout.minimumWidth: 120
                    configKey: "ocr_rec_model"
                    placeholderText: "Full path to a custom .onnx rec model"
                }
            }
            SettingRow {
                resetKey: "ocr_color_mode"
                label: "Color filter"
                description: "Grayscale suits most games; Preserve color helps colored dialogue text; Bright text isolates light outlined text on translucent boxes"
                AppComboBox {
                    Layout.preferredWidth: 200
                    model: ["gray", "color", "bright"]
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.ocr_color_mode || "gray"))
                    onActivated: App.settings.setValue("ocr_color_mode", model[currentIndex])
                }
            }
            SettingRow {
                resetKey: "ocr_vertical_text"
                label: "Vertical text (RTL)"
                description: "Sort columns right-to-left for vertical Japanese textboxes"
                AppSwitch {
                    checked: App.settings.values.ocr_vertical_text
                    onToggled: App.settings.setValue("ocr_vertical_text", checked)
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
                AppSwitch {
                    checked: App.settings.values.tp_remove_controls
                    onToggled: App.settings.setValue("tp_remove_controls", checked)
                }
            }
            SettingRow {
                resetKey: "tp_normalize_unicode"
                label: "Normalize Unicode (NFKC)"
                description: "Normalizes full-width Latin and collapses extra spaces"
                AppSwitch {
                    checked: App.settings.values.tp_normalize_unicode
                    onToggled: App.settings.setValue("tp_normalize_unicode", checked)
                }
            }
            SettingRow {
                resetKey: "tp_strip_html"
                label: "Strip HTML/markup tags"
                AppSwitch {
                    checked: App.settings.values.tp_strip_html
                    onToggled: App.settings.setValue("tp_strip_html", checked)
                }
            }
            SettingRow {
                resetKey: "tp_strip_braces"
                label: "Strip furigana braces"
                description: "Keeps base kanji from {漢字/かんじ}"
                AppSwitch {
                    checked: App.settings.values.tp_strip_braces
                    onToggled: App.settings.setValue("tp_strip_braces", checked)
                }
            }
            SettingRow {
                resetKey: "tp_collapse_newlines"
                label: "Join line breaks"
                AppSwitch {
                    checked: App.settings.values.tp_collapse_newlines
                    onToggled: App.settings.setValue("tp_collapse_newlines", checked)
                }
            }
            SettingRow {
                resetKey: "tp_dedup"
                label: "Deduplicate repeated streams"
                description: "Collapses repeated substrings (keeps numbers like 1000 and ellipses intact)"
                AppSwitch {
                    checked: App.settings.values.tp_dedup
                    onToggled: App.settings.setValue("tp_dedup", checked)
                }
            }
            Text {
                text: "Pre-translation replace rules (optional · one 'find => replace' per line, prefix 're:' for regex)"
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            TextArea {
                id: replaceRulesField
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(76, contentHeight + topPadding + bottomPadding)
                text: App.settings.values.replace_rules_text || ""
                placeholderText: "e.g.  l'm => I'm"
                wrapMode: TextArea.Wrap
                color: Colors.colors.textPrimary
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontSmall
                background: Rectangle {
                    radius: Colors.metrics.radiusSm
                    color: Colors.colors.inputBg
                    border.width: 1
                    border.color: replaceRulesField.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
                }
                onTextChanged: {
                    if (text !== (App.settings.values.replace_rules_text || ""))
                        App.settings.setValue("replace_rules_text", text)
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
