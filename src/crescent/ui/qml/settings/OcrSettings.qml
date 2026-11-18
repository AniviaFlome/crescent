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
            title: "OCR engine"
            subtitle: "RapidOCR is the primary engine; MangaOCR is a Japanese fallback"

            SettingRow {
                resetKey: "ocr_engine"
                label: "Engine"
                description: "Auto uses RapidOCR and falls back to MangaOCR when it finds nothing. Online engines (ocrspace, gvision) send captures over the network — pair them with manual OCR or a slow interval, not the fast poll loop (OCR.space free tier allows 500/day)"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["auto", "rapid", "manga", "tesseract", "ocrspace", "gvision"]
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.ocr_engine))
                    onActivated: App.settings.setValue("ocr_engine", model[currentIndex])
                }
            }
            SettingRow {
                visible: App.settings.values.ocr_engine === "ocrspace"
                resetKey: "ocrspace_api_key"
                label: "OCR.space API key"
                description: "Free key at ocr.space; engine 2, language follows the source setting"
                AppTextField {
                    Layout.preferredWidth: 260
                    text: App.settings.values.ocrspace_api_key
                    placeholderText: "API key"
                    onEditingFinished: App.settings.setValue("ocrspace_api_key", text)
                }
            }
            SettingRow {
                visible: App.settings.values.ocr_engine === "gvision"
                resetKey: "gvision_api_key"
                label: "Google Cloud Vision key"
                description: "API key with Cloud Vision enabled; returns per-block text boxes"
                AppTextField {
                    Layout.preferredWidth: 260
                    text: App.settings.values.gvision_api_key
                    placeholderText: "API key"
                    onEditingFinished: App.settings.setValue("gvision_api_key", text)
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
                AppTextField {
                    id: recModelCustom
                    visible: recModelCombo.currentIndex === recModelCombo.keys.length - 1
                    Layout.fillWidth: true
                    Layout.minimumWidth: 120
                    text: App.settings.values.ocr_rec_model
                    placeholderText: "Full path to a custom .onnx rec model"
                    onEditingFinished: App.settings.setValue("ocr_rec_model", text)
                }
            }
            SettingRow {
                label: "Reuse similar translations"
                description: "Skip the translator when OCR text barely changed"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["off", "lenient", "balanced", "strict"]
                    currentIndex: {
                        var v = Number(App.settings.values.ocr_reuse_threshold)
                        if (!(v > 0)) return 0
                        if (v <= 0.8) return 1
                        if (v <= 0.9) return 2
                        return 3
                    }
                    onActivated: App.settings.setValue(
                        "ocr_reuse_threshold", [0, 0.8, 0.9, 0.98][currentIndex])
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Text cleanup"
            subtitle: "Always on"

            Text {
                text: "Furigana removal, CJK punctuation normalization, whitespace "
                      + "collapse and typewriter stutter cleanup run after every OCR pass."
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
