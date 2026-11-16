import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Card {
    id: root
    title: "Let's get Crescent reading your game"
    subtitle: "Three quick steps. You can change everything later in Settings."

    RowLayout {
        Layout.fillWidth: true
        spacing: 12

        StatusDot { state: App.regionValid ? "ok" : "idle" }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text {
                text: "1. Select the dialogue box"
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontBody
                font.weight: Font.Medium
            }
            Text {
                text: "Draw a box around the text your game shows."
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }
        AppButton {
            text: "Select region"
            variant: "secondary"
            iconName: "crop"
            onClicked: App.pickRegion()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 12

        StatusDot { state: App.ocrAvailable ? "ok" : "down" }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text {
                text: "2. Reading text"
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontBody
                font.weight: Font.Medium
            }
            Text {
                text: App.ocrAvailable ? "RapidOCR is ready." : "RapidOCR isn't installed, so Crescent can't read text."
                color: App.ocrAvailable ? Colors.colors.textSecondary : Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }
        AppButton {
            visible: !App.ocrAvailable
            text: "Copy install"
            variant: "ghost"
            onClicked: App.copyText("pip install -e '.[ocr]'")
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 12

        StatusDot { state: App.providers.enabledNames.length > 0 ? "ok" : "idle" }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text {
                text: "3. Translating"
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontBody
                font.weight: Font.Medium
            }
            Text {
                text: "Google (free) needs no setup. Add a local model for names and context."
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }
        AppButton {
            text: "Add provider"
            variant: "ghost"
            onClicked: {
                App.setCurrentPage(3)
                App.setSettingsPage(3)
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Item { Layout.fillWidth: true }
        AppButton {
            text: "Skip setup"
            variant: "ghost"
            onClicked: App.skipOnboarding()
        }
    }
}
