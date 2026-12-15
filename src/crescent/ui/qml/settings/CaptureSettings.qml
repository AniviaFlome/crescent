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
            title: "Capture"
            subtitle: "How Crescent grabs the game frame"

            SettingRow {
                resetKey: "capture_backend"
                label: "Backend"
                description: "Auto tries portal, then grim, then mss (X11 only)"
                SettingComboBox {
                    Layout.preferredWidth: 160
                    configKey: "capture_backend"
                    model: ["auto", "portal", "grim", "mss"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Capture backend"
                }
            }

            SettingRow {
                resetKey: "interval_ms"
                label: "Poll interval"
                description: "Milliseconds between captures in Periodic mode (0.1–100 s)"
                visible: App.settings.values.ocr_auto_mode === "period"
                SettingSpinBox {
                    configKey: "interval_ms"
                    from: 100; to: 100000; stepSize: 100
                    suffix: " ms"
                    Accessible.name: "Poll interval"
                }
            }

            SettingRow {
                resetKey: "ocr_auto_mode"
                label: "OCR trigger"
                description: App.settings.values.ocr_auto_mode === "analysis"
                             ? "Poll automatically, OCR once each new line settles"
                             : (App.settings.values.ocr_auto_mode === "trigger"
                                ? "Manual hotkey only (F8 / crescent --trigger) — no automatic polling"
                                : "OCR once per poll interval")
                SettingComboBox {
                    Layout.preferredWidth: 180
                    configKey: "ocr_auto_mode"
                    model: ["period", "analysis", "trigger"]
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "OCR trigger"
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "fast_tick_ms"
                label: "Update poll"
                description: "Milliseconds between frame checks; OCR runs only on a settled change"
                SettingSpinBox {
                    configKey: "fast_tick_ms"
                    from: 100; to: 2000; stepSize: 50
                    suffix: " ms"
                    Accessible.name: "Update poll"
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "image_stability_threshold"
                label: "Settle threshold"
                description: "How alike two frames must be to count as settled (typewriter text)"
                SettingSpinBox {
                    configKey: "image_stability_threshold"
                    from: 0; to: 100; stepSize: 1
                    scaleFactor: 100
                    suffix: "%"
                    Accessible.name: "Settle threshold"
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "image_consistency_threshold"
                label: "Change threshold"
                description: "How different a frame must be from the last OCR to re-translate"
                SettingSpinBox {
                    configKey: "image_consistency_threshold"
                    from: 0; to: 100; stepSize: 1
                    scaleFactor: 100
                    suffix: "%"
                    Accessible.name: "Change threshold"
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "fast_tick_ms"
                label: "Settle poll"
                description: "Milliseconds between stability checks after a trigger"
                SettingSpinBox {
                    configKey: "fast_tick_ms"
                    from: 100; to: 2000; stepSize: 50
                    suffix: " ms"
                    Accessible.name: "Settle poll"
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "ocr_trigger_delay_ms"
                label: "Trigger delay"
                description: "Milliseconds to wait after the trigger before stability checks"
                SettingSpinBox {
                    configKey: "ocr_trigger_delay_ms"
                    from: 0; to: 10000; stepSize: 100
                    suffix: " ms"
                    Accessible.name: "Trigger delay"
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "ocr_trigger_stable_similarity"
                label: "Stable threshold"
                description: "How alike two frames must be to count as stopped changing"
                SettingSpinBox {
                    configKey: "ocr_trigger_stable_similarity"
                    from: 50; to: 100; stepSize: 1
                    scaleFactor: 100
                    fallbackValue: 0.95
                    suffix: "%"
                    Accessible.name: "Stable threshold"
                }
            }

            SettingRow {
                resetKey: "ocr_text_diff"
                label: "Text difference"
                description: "Skip results within this edit distance of the last line (0 = off)"
                SettingSpinBox {
                    configKey: "ocr_text_diff"
                    from: 0; to: 100000; stepSize: 1
                    Accessible.name: "Text difference"
                }
            }

            SettingRow {
                resetKey: "show_ocr_boxes"
                label: "Show OCR boxes"
                description: "Draw RapidOCR boxes on the capture preview"
                SettingSwitch {
                    configKey: "show_ocr_boxes"
                    Accessible.name: "Show OCR boxes"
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
                text: App.settings.values.ocr_auto_mode === "analysis"
                      ? "Nothing pinned — analysis mode captures the desktop region at 250 ms+ (pin a window for zero-copy PipeWire polling)."
                      : "Nothing pinned — capture reads the desktop region."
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
                    Accessible.description: "Pin a game window with the desktop portal"
                    onClicked: App.selectPortalWindow()
                }
                AppButton {
                    text: "Pick window part…"
                    iconName: "crop"
                    enabled: App.portalPinned && App.portalSourceType === "window"
                    Accessible.description: "Select the dialogue area inside the pinned window"
                    onClicked: App.pickWindowRegion()
                }
                AppButton {
                    text: "Select monitor…"
                    iconName: "monitor"
                    enabled: App.portalAvailable
                    variant: "ghost"
                    Accessible.description: "Pin a monitor with the desktop portal"
                    onClicked: App.selectPortalMonitor()
                }
                AppButton {
                    text: "Clear pin"
                    iconName: "x"
                    enabled: App.portalPinned
                    variant: "ghost"
                    Accessible.description: "Remove the pinned window or monitor"
                    onClicked: App.clearPortalSource()
                }
            }

            SettingRow {
                resetKey: "portal_pinned_only"
                label: "Pinned only"
                description: "Never fall back to desktop capture when pinned"
                SettingSwitch {
                    configKey: "portal_pinned_only"
                    Accessible.name: "Pinned only"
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
