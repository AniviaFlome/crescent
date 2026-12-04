import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: Colors.metrics.spacing16
        anchors.topMargin: Colors.metrics.spacing16
        anchors.bottomMargin: Colors.metrics.spacing16
        anchors.rightMargin: 0
        spacing: Colors.metrics.spacing16

        PageHeader {
            Layout.rightMargin: Colors.metrics.spacing16
            title: "Diagnostics"
            subtitle: "Check capabilities and inspect complete error details."
            AppButton {
                text: "Refresh"
                iconName: "refresh-cw"
                variant: "ghost"
                onClicked: App.refreshDiagnostics()
            }
            AppButton {
                text: "Copy report"
                iconName: "copy"
                variant: "secondary"
                onClicked: App.copyDiagnostics()
            }
        }
        AppScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            rightPadding: Colors.metrics.spacing16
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
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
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
                                    text: modelData.detail
                                    textFormat: Text.PlainText
                                    color: modelData.ok ? Colors.colors.textSecondary : Colors.colors.warning
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    wrapMode: Text.WrapAnywhere
                                }
                                Badge {
                                    text: modelData.ok ? "OK" : "Missing"
                                    tone: modelData.ok ? "success" : "warning"
                                }
                            }
                            Text {
                                visible: !modelData.ok && (modelData.hint || "") !== ""
                                text: modelData.hint || ""
                                textFormat: Text.PlainText
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                Layout.fillWidth: true
                                Layout.leftMargin: 20
                                wrapMode: Text.Wrap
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
                                    text: {
                                        if (model.status === "ok") return "OK"
                                        if (model.status === "error" || model.status === "down") return "Failed"
                                        if (model.status === "checking") return "Testing"
                                        return "Not tested"
                                    }
                                    tone: {
                                        if (model.status === "ok") return "success"
                                        if (model.status === "error" || model.status === "down") return "danger"
                                        if (model.status === "checking") return "info"
                                        return "muted"
                                    }
                                }
                                Badge {
                                    text: model.enabled ? "Enabled" : "Disabled"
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
                                color: (model.status === "error" || model.status === "down")
                                       ? Colors.colors.warning : Colors.colors.textSecondary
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
                    subtitle: "Refresh or copy full diagnostic details."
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
