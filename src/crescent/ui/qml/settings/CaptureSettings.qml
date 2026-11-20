import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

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
                description: "Auto tries portal, then grim, then mss (X11 only)"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["auto", "portal", "grim", "mss"]
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.capture_backend))
                    onActivated: App.settings.setValue("capture_backend", model[currentIndex])
                }
            }

            SettingRow {
                resetKey: "interval_ms"
                label: "Poll interval"
                description: "Milliseconds between captures (Periodic mode; 0.1–100 s)"
                visible: App.settings.values.ocr_auto_mode === "period"
                AppSpinBox {
                    from: 100; to: 100000; stepSize: 100
                    suffix: " ms"
                    value: App.settings.values.interval_ms
                    onValueModified: App.settings.setValue("interval_ms", value)
                }
            }

            SettingRow {
                resetKey: "ocr_auto_mode"
                label: "OCR trigger"
                description: App.settings.values.ocr_auto_mode === "analysis"
                             ? "Poll fast, OCR only when the frame settles and changes"
                             : (App.settings.values.ocr_auto_mode === "trigger"
                                ? "OCR after a trigger, once the frame stops changing"
                                : "OCR once per poll interval")
                AppComboBox {
                    Layout.preferredWidth: 180
                    model: ["period", "analysis", "trigger"]
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.ocr_auto_mode))
                    onActivated: App.settings.setValue("ocr_auto_mode", model[currentIndex])
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "fast_tick_ms"
                label: "Update poll"
                description: "Milliseconds between frame checks; OCR runs only on a settled change"
                AppSpinBox {
                    from: 100; to: 1000; stepSize: 50
                    value: App.settings.values.fast_tick_ms
                    onValueModified: App.settings.setValue("fast_tick_ms", value)
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "image_stability_threshold"
                label: "Settle threshold"
                description: "How alike two frames must be to count as settled (typewriter text)"
                AppSpinBox {
                    from: 0; to: 100; stepSize: 1
                    value: Math.round(App.settings.values.image_stability_threshold * 100)
                    onValueModified: App.settings.setValue("image_stability_threshold", value / 100)
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "analysis"
                resetKey: "image_consistency_threshold"
                label: "Change threshold"
                description: "How different a frame must be from the last OCR to re-translate"
                AppSpinBox {
                    from: 0; to: 100; stepSize: 1
                    value: Math.round(App.settings.values.image_consistency_threshold * 100)
                    onValueModified: App.settings.setValue("image_consistency_threshold", value / 100)
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "fast_tick_ms"
                label: "Settle poll"
                description: "Milliseconds between stability checks after a trigger"
                AppSpinBox {
                    from: 100; to: 1000; stepSize: 50
                    value: App.settings.values.fast_tick_ms
                    onValueModified: App.settings.setValue("fast_tick_ms", value)
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "ocr_trigger_delay_ms"
                label: "Trigger delay"
                description: "Milliseconds to wait after the trigger before stability checks"
                AppSpinBox {
                    from: 0; to: 10000; stepSize: 100
                    suffix: " ms"
                    value: App.settings.values.ocr_trigger_delay_ms
                    onValueModified: App.settings.setValue("ocr_trigger_delay_ms", value)
                }
            }

            SettingRow {
                visible: App.settings.values.ocr_auto_mode === "trigger"
                resetKey: "ocr_trigger_stable_similarity"
                label: "Stable threshold"
                description: "How alike two frames must be to count as stopped changing"
                AppSpinBox {
                    from: 50; to: 100; stepSize: 1
                    value: Math.round(App.settings.values.ocr_trigger_stable_similarity * 100)
                    onValueModified: App.settings.setValue("ocr_trigger_stable_similarity", value / 100)
                }
            }

            SettingRow {
                resetKey: "ocr_text_diff"
                label: "Text difference"
                description: "Skip results within this edit distance of the last line (0 = off)"
                AppSpinBox {
                    from: 0; to: 100000; stepSize: 1
                    value: App.settings.values.ocr_text_diff
                    onValueModified: App.settings.setValue("ocr_text_diff", value)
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
                text: App.settings.values.ocr_auto_mode === "analysis"
                      ? "Nothing pinned — analysis mode falls back to the slower interval until you pin a window or monitor."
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
