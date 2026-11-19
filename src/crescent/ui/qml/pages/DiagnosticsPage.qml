import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing16
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "Diagnostics"
            subtitle: "Check capabilities and inspect complete error details."
            AppButton {
                text: "Copy report"
                iconName: "copy"
                variant: "secondary"
                onClicked: App.copyDiagnostics()
            }
            AppButton {
                text: "Run self-test"
                iconName: "zap"
                variant: "primary"
                onClicked: App.runSelfTest()
            }
        }
        ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            rightPadding: Colors.metrics.spacing12
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical: AppScrollBar {}

            ColumnLayout {
                width: scroll.availableWidth
                spacing: Colors.metrics.spacing16

                Card {
                    Layout.fillWidth: true
                    title: "Capabilities"
                    Repeater {
                        model: App.capabilities
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Colors.metrics.spacing12
                            StatusDot { state: modelData.ok ? "ok" : "down" }
                            Text {
                                text: modelData.name
                                color: Colors.colors.textPrimary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                Layout.preferredWidth: 160
                                wrapMode: Text.Wrap
                            }
                            Text {
                                text: (modelData.ok ? "Available · " : "Unavailable · ") + modelData.detail
                                textFormat: Text.PlainText
                                color: modelData.ok ? Colors.colors.textSecondary : Colors.colors.warning
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                wrapMode: Text.WrapAnywhere
                            }
                        }
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: "Self-test"
                    subtitle: "One capture → OCR → translation pass. This can contact your configured providers. Save settings before testing."
                    Repeater {
                        model: [
                            { key: "pipeline", label: "Pipeline" },
                            { key: "capture", label: "Capture" },
                            { key: "ocr", label: "OCR" },
                            { key: "translate", label: "Translate" }
                        ]
                        RowLayout {
                            readonly property var result: App.selfTest[modelData.key]
                            Layout.fillWidth: true
                            visible: modelData.key !== "pipeline" || result !== undefined
                            spacing: Colors.metrics.spacing12
                            StatusDot { state: parent.result ? (parent.result.ok ? "ok" : "down") : "idle" }
                            Text {
                                text: modelData.label
                                color: Colors.colors.textPrimary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                // Same label column as the Capabilities list above.
                                Layout.preferredWidth: 160
                            }
                            Text {
                                text: parent.result ? (parent.result.ok ? "Passed · " : "Failed · ") + parent.result.detail : "Not run / waiting for the previous stage"
                                textFormat: Text.PlainText
                                color: parent.result && !parent.result.ok ? Colors.colors.warning : Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                wrapMode: Text.WrapAnywhere
                            }
                            Text {
                                text: parent.result ? parent.result.ms + " ms" : ""
                                color: Colors.colors.textMuted
                                font.family: Colors.monoFamily
                                font.pixelSize: Colors.metrics.fontCaption
                            }
                        }
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: "Providers"
                    subtitle: App.providers.count > 0 ? "Test configured providers individually." : "No providers configured. Add one in Settings → Translation."
                    Repeater {
                        model: App.providers
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: Colors.metrics.spacing8
                            RowLayout {
                                Layout.fillWidth: true
                                ProviderRow {
                                    Layout.fillWidth: true
                                    display: model.display
                                    status: model.status
                                    detail: ""
                                }
                                Badge {
                                    text: model.enabled ? "enabled" : "disabled"
                                    tone: model.enabled ? "accent" : "muted"
                                }
                                AppButton {
                                    text: model.status === "checking" ? "Testing…" : "Test"
                                    variant: "ghost"
                                    enabled: model.status !== "checking"
                                    onClicked: App.testProvider(model.name)
                                }
                            }
                            Text {
                                visible: model.detail !== ""
                                text: model.detail
                                textFormat: Text.PlainText
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                Layout.fillWidth: true
                                wrapMode: Text.WrapAnywhere
                            }
                        }
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: "Report"
                    subtitle: "Copy report refreshes capability checks before copying."
                    TextArea {
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.max(260, contentHeight + topPadding + bottomPadding)
                        readOnly: true
                        selectByMouse: true
                        textFormat: TextEdit.PlainText
                        wrapMode: TextArea.Wrap
                        text: App.diagnosticsReport
                        color: Colors.colors.textSecondary
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        background: Rectangle {
                            radius: Colors.metrics.radiusSm
                            color: Colors.colors.inputBg
                            border.width: 1
                            border.color: Colors.colors.inputBorder
                        }
                    }
                }
                Item { Layout.preferredHeight: 1 }
            }
        }
    }
}
