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
                resetKey: "capture_backend"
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
                resetKey: "interval_ms"
                label: "Poll interval"
                description: "Milliseconds between capture attempts"
                AppSpinBox {
                    from: 200; to: 5000; stepSize: 50
                    value: App.settings.values.interval_ms
                    onValueModified: App.settings.setValue("interval_ms", value)
                }
            }

            SettingRow {
                resetKey: "show_ocr_boxes"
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
            subtitle: "Pin a window and OCR follows it even while you browse elsewhere"

            Text {
                Layout.fillWidth: true
                visible: App.portalPinned
                text: "Pinned " + (App.portalSourceType || "window") + (App.portalSourceTitle ? ": " + App.portalSourceTitle : "")
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
            }
            Text {
                Layout.fillWidth: true
                visible: !App.portalPinned
                text: "Nothing pinned — capture reads the desktop region."
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
            }

            Text {
                Layout.fillWidth: true
                visible: App.portalPinned && App.portalSourceType === "window"
                text: App.regionWindowLocal ? "OCR reads the picked part of this window."
                                            : "OCR reads the whole window until you Pick its part."
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
            }

            Flow {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Select window…"
                    iconName: "monitor"
                    enabled: App.portalAvailable
                    onClicked: App.selectPortalWindow()
                }
                AppButton {
                    text: "Pick window part…"
                    iconName: "crop"
                    enabled: App.portalPinned && App.portalSourceType === "window"
                    onClicked: App.pickWindowRegion()
                }
                AppButton {
                    text: "Select monitor…"
                    iconName: "monitor"
                    enabled: App.portalAvailable
                    variant: "ghost"
                    onClicked: App.selectPortalMonitor()
                }
                AppButton {
                    text: "Clear pin"
                    iconName: "x"
                    enabled: App.portalPinned
                    variant: "ghost"
                    onClicked: App.clearPortalSource()
                }
                AppButton {
                    text: "Test capture"
                    iconName: "zap"
                    onClicked: App.testCapture()
                }
                Badge {
                    text: App.portalAvailable ? (App.portalPinned ? "portal pinned" : "portal ready") : "portal unavailable"
                    tone: App.portalAvailable ? "success" : "warning"
                }
            }

            SettingRow {
                resetKey: "portal_pinned_only"
                label: "Pinned only"
                description: "Never fall back to desktop capture when pinned"
                AppSwitch {
                    checked: App.settings.values.portal_pinned_only
                    onToggled: App.settings.setValue("portal_pinned_only", checked)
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
