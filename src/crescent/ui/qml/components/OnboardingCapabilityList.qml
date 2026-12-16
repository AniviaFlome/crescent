import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    id: root
    property var capabilities: []

    Layout.fillWidth: true
    spacing: 10

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Badge {
            text: App.ocrAvailable
                  ? qsTranslate("OnboardingWizard", "OCR ready")
                  : qsTranslate("OnboardingWizard", "OCR missing")
            tone: App.ocrAvailable ? "success" : "warning"
        }
        Badge {
            text: App.portalAvailable
                  ? qsTranslate("OnboardingWizard", "Portal ready")
                  : (App.wayland
                     ? qsTranslate("OnboardingWizard", "Fallback capture")
                     : qsTranslate("OnboardingWizard", "X11 capture"))
            tone: App.portalAvailable || App.wayland ? "success" : "info"
        }
        Badge {
            text: App.enabledProviderNames.length > 0
                  ? (App.enabledProviderNames.length
                     + (App.enabledProviderNames.length === 1
                        ? qsTranslate("OnboardingWizard", " provider")
                        : qsTranslate("OnboardingWizard", " providers")))
                  : qsTranslate("OnboardingWizard", "No provider")
            tone: App.enabledProviderNames.length > 0 ? "success" : "warning"
        }
        Item { Layout.fillWidth: true }
    }
    Repeater {
        model: root.capabilities
        delegate: RowLayout {
            required property var modelData
            Layout.fillWidth: true
            spacing: 8

            IconImage {
                name: modelData.ok ? "check" : "x"
                size: 14
                color: modelData.ok
                       ? Colors.colors.success : Colors.colors.danger
                Layout.alignment: Qt.AlignTop
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                Text {
                    Layout.fillWidth: true
                    text: modelData.name || ""
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    font.weight: Font.Medium
                    wrapMode: Text.Wrap
                }
                Text {
                    Layout.fillWidth: true
                    text: String(modelData.detail || "")
                          + (modelData.tier === "optional"
                             ? qsTranslate("OnboardingWizard", " · optional")
                             : qsTranslate("OnboardingWizard", " · required"))
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    wrapMode: Text.Wrap
                }
            }
        }
    }
}
