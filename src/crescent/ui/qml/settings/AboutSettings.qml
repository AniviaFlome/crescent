import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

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
            title: qsTr("Crescent")
            subtitle: qsTr("Linux LunaTranslator alternative · OCR-first")

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Badge { text: qsTr("v") + App.version; tone: "accent" }
                Badge { text: qsTr("GPL-3.0-only"); tone: "muted" }
                Item { Layout.fillWidth: true }
            }

            Text {
                text: qsTr("A game translator built around screen OCR: capture a dialogue box, ")
                      + qsTr("read it with RapidOCR or MangaOCR, translate it with a fallback ")
                      + qsTr("chain, and render a click-through subtitle above the game.")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Credits")

            Text {
                text: qsTr("Catppuccin palette · MIT\n")
                      + qsTr("Inter, JetBrains Mono, and Space Grotesk · SIL Open Font License\n")
                      + qsTr("Lucide icons · ISC\n")
                      + qsTr("PySide6 / Qt · LGPL-3.0")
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
            title: qsTr("Troubleshooting")
            subtitle: qsTr("Capabilities, provider checks and the self-test live in Diagnostics.")

            AppButton {
                text: qsTr("Open diagnostics")
                iconName: "activity"
                variant: "secondary"
                Accessible.description: qsTr("Open the Diagnostics page")
                onClicked: App.setCurrentPage(4)
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
