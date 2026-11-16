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
            title: "Capture"
            subtitle: "How Crescent grabs the game frame"

            SettingRow {
                label: "Backend"
                description: "Auto tries portal, then grim, then mss"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["auto", "portal", "grim", "mss"]
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.capture_backend))
                    onActivated: App.settings.setValue("capture_backend", model[currentIndex])
                }
            }

            SettingRow {
                label: "Poll interval"
                description: "Milliseconds between capture attempts"
                AppSpinBox {
                    from: 200; to: 5000; stepSize: 50
                    value: App.settings.values.interval_ms
                    onValueModified: App.settings.setValue("interval_ms", value)
                }
            }

            SettingRow {
                label: "Show OCR boxes"
                description: "Draw RapidOCR boxes on the capture preview"
                AppSwitch {
                    checked: App.settings.values.show_ocr_boxes
                    onToggled: App.settings.setValue("show_ocr_boxes", checked)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Portal"
            subtitle: "The compositor picker is the most reliable Wayland path"

            Flow {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Select portal source"
                    iconName: "monitor"
                    enabled: App.portalAvailable
                    onClicked: App.selectPortal()
                }
                AppButton {
                    text: "Test capture"
                    iconName: "zap"
                    onClicked: App.testCapture()
                }
                Badge {
                    text: App.portalAvailable ? "portal ready" : "portal unavailable"
                    tone: App.portalAvailable ? "success" : "warning"
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Capabilities"

            Repeater {
                model: App.capabilities

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    visible: ["ScreenCast portal", "Screenshot portal", "grim", "slurp",
                              "GTK layer-shell", "mss monitors"].indexOf(modelData.name) >= 0

                    StatusDot { state: modelData.ok ? "ok" : "down" }
                    Text {
                        text: modelData.name
                        color: Colors.colors.textPrimary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontSmall
                        Layout.preferredWidth: 150
                        wrapMode: Text.Wrap
                    }
                    Text {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        wrapMode: Text.WrapAnywhere
                        text: modelData.detail
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                    }
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
