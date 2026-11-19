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
        anchors.margins: Colors.metrics.spacing16
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "Settings"
            subtitle: App.settings.dirty ? "Unsaved changes · Save to persist and apply settings." : "Configure capture, translation and subtitles."

            AppButton {
                text: "Revert"
                variant: "ghost"
                enabled: App.settings.dirty
                onClicked: App.revertSettings()
            }
            AppButton {
                text: "Reset defaults"
                iconName: "refresh-cw"
                variant: "ghost"
                onClicked: resetDialog.open()
            }
            AppButton {
                text: "Save settings"
                iconName: "check"
                variant: "primary"
                enabled: App.settings.dirty
                onClicked: App.saveSettings()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.preferredWidth: 160
                Layout.fillHeight: true
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 1
                border.color: Colors.colors.border

                ScrollView {
                    id: navigation
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: navigation.availableWidth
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
                    }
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

    Dialog {
        id: resetDialog
        title: "Reset all settings?"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(420, page.width - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Text {
            width: resetDialog.availableWidth
            text: "Reset every setting to its default? Save afterwards to apply."
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontBody
            wrapMode: Text.Wrap
        }
        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.border
        }
        onAccepted: App.resetSettingsToDefaults()
    }
}
