import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root
    implicitHeight: content.implicitHeight + 24
    radius: Colors.metrics.radiusMd
    color: Colors.colors.accentFaint
    border.width: 1
    border.color: Colors.colors.border

    RowLayout {
        id: content
        anchors.fill: parent
        anchors.margins: 12
        spacing: 12
        IconImage { name: "circle-help"; size: 20; color: Colors.colors.accent }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4
            Text {
                Layout.fillWidth: true
                text: "A quick start, then back to your game"
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontBody
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }
            Text {
                Layout.fillWidth: true
                readonly property string captureKey: App.shortcuts.capture || "Capture once"
                text: !App.ocrAvailable
                    ? "OCR is unavailable. Open Diagnostics to check the installation."
                    : (App.wayland && App.portalAvailable
                       ? "1  Pick a dialogue region    ·    2  Press " + captureKey + " to test    ·    3  Start translating\nTip: use Pin window (⋯) so capture follows the game on Wayland."
                       : "1  Pick a dialogue region    ·    2  Press " + captureKey + " to test    ·    3  Start translating")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
            }
        }
        AppButton {
            text: App.ocrAvailable ? "Got it" : "Diagnostics"
            variant: "ghost"
            onClicked: App.ocrAvailable ? App.skipOnboarding() : App.setCurrentPage(4)
        }
        IconButton {
            visible: !App.ocrAvailable
            iconName: "x"
            tooltip: "Dismiss getting started"
            onClicked: App.skipOnboarding()
        }
    }
}
