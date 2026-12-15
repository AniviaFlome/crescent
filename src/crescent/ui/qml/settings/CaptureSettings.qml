import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

AppScrollView {
    id: root
    clip: true
    rightPadding: Colors.metrics.spacing16
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: qsTr("Capture")
            subtitle: qsTr("How Crescent grabs the game frame")

            SettingRow {
                resetKey: "capture_backend"
                label: qsTr("Backend")
                description: qsTr("Auto tries portal, then grim, then mss (X11 only)")
                SettingComboBox {
                    Layout.preferredWidth: 160
                    configKey: "capture_backend"
                    model: ["auto", "portal", "grim", "mss"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Capture backend")
                }
            }

            SettingRow {
                resetKey: "interval_ms"
                label: qsTr("Poll interval")
                description: qsTr("Milliseconds between captures in Periodic mode (0.1–100 s)")
                visible: App.settings.values.ocr_auto_mode === "period"
                SettingSpinBox {
                    configKey: "interval_ms"
                    from: 100; to: 100000; stepSize: 100
                    suffix: " ms"
                    Accessible.name: qsTr("Poll interval")
                }
            }

            SettingRow {
                resetKey: "ocr_auto_mode"
                label: qsTr("OCR trigger")
                description: App.settings.values.ocr_auto_mode === "analysis"
                             ? qsTr("Poll automatically, OCR once each new line settles")
                             : (App.settings.values.ocr_auto_mode === "trigger"
                                ? qsTr("Manual hotkey only (F8 / crescent --trigger) — no automatic polling")
                                : qsTr("OCR once per poll interval"))
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "ocr_auto_mode"
                    model: ["period", "analysis", "trigger"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("OCR trigger")
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "fast_tick_ms"
                label: qsTr("Update poll")
                description: qsTr("Milliseconds between frame checks; OCR runs only on a settled change")
                SettingSpinBox {
                    configKey: "fast_tick_ms"
                    from: 100; to: 2000; stepSize: 50
                    suffix: " ms"
                    Accessible.name: qsTr("Update poll")
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "image_stability_threshold"
                label: qsTr("Settle threshold")
                description: qsTr("How alike two frames must be to count as settled (typewriter text)")
                SettingSpinBox {
                    configKey: "image_stability_threshold"
                    from: 0; to: 100; stepSize: 1
                    scaleFactor: 100
                    suffix: "%"
                    Accessible.name: qsTr("Settle threshold")
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "image_consistency_threshold"
                label: qsTr("Change threshold")
                description: qsTr("How different a frame must be from the last OCR to re-translate")
                SettingSpinBox {
                    configKey: "image_consistency_threshold"
                    from: 0; to: 100; stepSize: 1
                    scaleFactor: 100
                    suffix: "%"
                    Accessible.name: qsTr("Change threshold")
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "fast_tick_ms"
                label: qsTr("Settle poll")
                description: qsTr("Milliseconds between stability checks after a trigger")
                SettingSpinBox {
                    configKey: "fast_tick_ms"
                    from: 100; to: 2000; stepSize: 50
                    suffix: " ms"
                    Accessible.name: qsTr("Settle poll")
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "ocr_trigger_delay_ms"
                label: qsTr("Trigger delay")
                description: qsTr("Milliseconds to wait after the trigger before stability checks")
                SettingSpinBox {
                    configKey: "ocr_trigger_delay_ms"
                    from: 0; to: 10000; stepSize: 100
                    suffix: " ms"
                    Accessible.name: qsTr("Trigger delay")
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "ocr_trigger_stable_similarity"
                label: qsTr("Stable threshold")
                description: qsTr("How alike two frames must be to count as stopped changing")
                SettingSpinBox {
                    configKey: "ocr_trigger_stable_similarity"
                    from: 50; to: 100; stepSize: 1
                    scaleFactor: 100
                    fallbackValue: 0.95
                    suffix: "%"
                    Accessible.name: qsTr("Stable threshold")
                }
            }

            SettingRow {
                resetKey: "ocr_text_diff"
                label: qsTr("Text difference")
                description: qsTr("Skip results within this edit distance of the last line (0 = off)")
                SettingSpinBox {
                    configKey: "ocr_text_diff"
                    from: 0; to: 100000; stepSize: 1
                    Accessible.name: qsTr("Text difference")
                }
            }

            SettingRow {
                resetKey: "show_ocr_boxes"
                label: qsTr("Show OCR boxes")
                description: qsTr("Draw RapidOCR boxes on the capture preview")
                SettingSwitch {
                    configKey: "show_ocr_boxes"
                    Accessible.name: qsTr("Show OCR boxes")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Portal")
            subtitle: qsTr("Pin a window and OCR follows it even while you browse elsewhere")

            Text {
                Layout.fillWidth: true
                visible: App.portalPinned
                text: qsTr("Pinned ") + (App.portalSourceType || qsTr("window")) + (App.portalSourceTitle ? ": " + App.portalSourceTitle : "")
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
            }
            Text {
                Layout.fillWidth: true
                visible: !App.portalPinned
                text: App.settings.values.ocr_auto_mode === "analysis"
                      ? qsTr("Nothing pinned — analysis mode captures the desktop region at 250 ms+ (pin a window for zero-copy PipeWire polling).")
                      : qsTr("Nothing pinned — capture reads the desktop region.")
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
            }

            Text {
                Layout.fillWidth: true
                visible: App.portalPinned && App.portalSourceType === "window"
                text: App.regionWindowLocal ? qsTr("OCR reads the picked part of this window.")
                                            : qsTr("OCR reads the whole window until you Pick its part.")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
            }

            Flow {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: qsTr("Select window…")
                    iconName: "monitor"
                    enabled: App.portalAvailable
                    Accessible.description: qsTr("Pin a game window with the desktop portal")
                    onClicked: App.selectPortalWindow()
                }
                AppButton {
                    text: qsTr("Pick window part…")
                    iconName: "crop"
                    enabled: App.portalPinned && App.portalSourceType === "window"
                    Accessible.description: qsTr("Select the dialogue area inside the pinned window")
                    onClicked: App.pickWindowRegion()
                }
                AppButton {
                    text: qsTr("Select monitor…")
                    iconName: "monitor"
                    enabled: App.portalAvailable
                    variant: "ghost"
                    Accessible.description: qsTr("Pin a monitor with the desktop portal")
                    onClicked: App.selectPortalMonitor()
                }
                AppButton {
                    text: qsTr("Clear pin")
                    iconName: "x"
                    enabled: App.portalPinned
                    variant: "ghost"
                    Accessible.description: qsTr("Remove the pinned window or monitor")
                    onClicked: App.clearPortalSource()
                }
            }

            SettingRow {
                resetKey: "portal_pinned_only"
                label: qsTr("Pinned only")
                description: qsTr("Never fall back to desktop capture when pinned")
                SettingSwitch {
                    configKey: "portal_pinned_only"
                    Accessible.name: qsTr("Pinned only")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Capabilities")

            Repeater {
                model: App.capabilities

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    visible: ["ScreenCast portal", "Screenshot portal", "grim", "slurp",
                              "GTK layer-shell", "X11 monitors (mss)"].indexOf(modelData.name) >= 0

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
