import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../settings"

Item {
    id: page

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing24
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "Settings"
            subtitle: "Changes apply when you save."

            AppButton {
                text: "Save settings"
                iconName: "check"
                variant: "primary"
                onClicked: App.saveSettings()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.preferredWidth: 176
                Layout.fillHeight: true
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 1
                border.color: Colors.colors.border

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 2

                    Repeater {
                        model: [
                            { icon: "sliders-horizontal", label: "General" },
                            { icon: "monitor", label: "Capture" },
                            { icon: "scan", label: "OCR" },
                            { icon: "languages", label: "Translation" },
                            { icon: "captions", label: "Overlay" },
                            { icon: "keyboard", label: "Hotkeys" },
                            { icon: "terminal", label: "Advanced" },
                            { icon: "info", label: "About" }
                        ]

                        NavItem {
                            Layout.fillWidth: true
                            iconName: modelData.icon
                            label: modelData.label
                            active: index === App.settingsPage
                            onClicked: App.setSettingsPage(index)
                        }
                    }

                    Item { Layout.fillHeight: true }
                }
            }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: App.settingsPage

                GeneralSettings {}
                CaptureSettings {}
                OcrSettings {}
                TranslationSettings {}
                OverlaySettings {}
                HotkeySettings {}
                AdvancedSettings {}
                AboutSettings {}
            }
        }
    }
}
