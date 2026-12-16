import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    Layout.fillWidth: true
    implicitHeight: captureStatus.implicitHeight + 24
    radius: Colors.metrics.radiusSm
    color: Colors.colors.base
    border.width: 1
    border.color: Colors.colors.border

    RowLayout {
        id: captureStatus
        anchors.fill: parent
        anchors.margins: 12
        spacing: 10

        StatusDot {
            state: App.regionValid ? "ok" : "idle"
            Layout.alignment: Qt.AlignTop
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2

            Text {
                Layout.fillWidth: true
                text: App.regionValid
                      ? App.regionText
                      : qsTranslate("OnboardingWizard", "No region selected yet")
                color: Colors.colors.textPrimary
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontSmall
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }
            Text {
                Layout.fillWidth: true
                text: App.portalPinned
                      ? (qsTranslate("OnboardingWizard", "Pinned ")
                         + (App.portalSourceType
                            || qsTranslate("OnboardingWizard", "source"))
                         + (App.portalSourceTitle
                            ? (": " + App.portalSourceTitle) : ""))
                      : (App.portalAvailable
                         ? qsTranslate("OnboardingWizard", "Desktop capture ready — portable screenshots or pick a region.")
                         : qsTranslate("OnboardingWizard", "Grim/MSS fallback capture — pick a region on screen."))
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }
        }
    }
}
