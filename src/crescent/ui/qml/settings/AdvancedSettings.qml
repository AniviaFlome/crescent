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
            title: "Configuration"

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Open config folder"
                    iconName: "folder-open"
                    onClicked: App.openConfigFolder()
                }
                AppButton {
                    text: "Copy config JSON"
                    iconName: "copy"
                    variant: "secondary"
                    onClicked: App.copyText(JSON.stringify(App.settings.values, null, 2))
                }
                AppButton {
                    text: "Revert"
                    iconName: "refresh-cw"
                    variant: "ghost"
                    onClicked: App.revertSettings()
                }
                Item { Layout.fillWidth: true }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Onboarding"

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    text: "Show the setup checklist on the Live page again."
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
                AppButton {
                    text: "Show onboarding"
                    variant: "secondary"
                    onClicked: App.resetOnboarding()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Experimental"

            Text {
                text: "The Textractor-style hook backend (Frida / /proc/PID/mem) is "
                      + "available on the CLI but is not exposed in this UI yet. "
                      + "OCR remains the supported path."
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
