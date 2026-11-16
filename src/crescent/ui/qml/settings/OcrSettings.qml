import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

ScrollView {
    id: root
    clip: true
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        width: root.width - 16
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: "OCR engine"
            subtitle: "RapidOCR is the primary engine; MangaOCR is a Japanese fallback"

            SettingRow {
                label: "Engine"
                description: "Auto uses RapidOCR and falls back to MangaOCR when it finds nothing"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["auto", "rapid", "manga"]
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.ocr_engine))
                    onActivated: App.settings.setValue("ocr_engine", model[currentIndex])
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
                    visible: modelData.name === "RapidOCR" || modelData.name === "MangaOCR"

                    StatusDot { state: modelData.ok ? "ok" : "down" }
                    Text {
                        text: modelData.name
                        color: Colors.colors.textPrimary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontSmall
                        Layout.fillWidth: true
                    }
                    Text {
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
