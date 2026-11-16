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
            title: "Configuration"
            subtitle: "Copied JSON includes API keys. Share only with people you trust."

            Flow {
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
                    enabled: App.settings.dirty
                    onClicked: App.revertSettings()
                }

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
                text: "The experimental Textractor-style hook backend (Frida / /proc/PID/mem) "
                      + "is available under Profiles → Game & hooks and on the CLI. "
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
