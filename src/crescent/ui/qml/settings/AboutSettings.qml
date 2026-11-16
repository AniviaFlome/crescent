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
            title: "Crescent"
            subtitle: "Linux LunaTranslator alternative · OCR-first"

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Badge { text: "v" + App.version; tone: "accent" }
                Badge { text: "GPL-3.0-only"; tone: "muted" }
                Item { Layout.fillWidth: true }
            }

            Text {
                text: "A game translator built around screen OCR: capture a dialogue box, "
                      + "read it with RapidOCR or MangaOCR, translate it with a fallback "
                      + "chain, and render a click-through subtitle above the game."
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Credits"

            Text {
                text: "Catppuccin palette · MIT\n"
                      + "Inter and JetBrains Mono · SIL Open Font License\n"
                      + "Lucide icons · ISC\n"
                      + "PySide6 / Qt · LGPL-3.0"
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                lineHeight: 1.5
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Diagnostics"

            Flow {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Copy diagnostics report"
                    iconName: "copy"
                    onClicked: App.copyDiagnostics()
                }
                AppButton {
                    text: "Run self-test"
                    iconName: "zap"
                    variant: "secondary"
                    onClicked: App.runSelfTest()
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
