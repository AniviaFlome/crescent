import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing24
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "Diagnostics"
            subtitle: "What Crescent can see and what it is using"

            AppButton {
                text: "Run self-test"
                iconName: "zap"
                variant: "primary"
                onClicked: App.runSelfTest()
            }
            AppButton {
                text: "Copy report"
                iconName: "copy"
                variant: "secondary"
                onClicked: App.copyDiagnostics()
            }
        }

        ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ScrollBar.vertical: AppScrollBar {}

            ColumnLayout {
                width: scroll.width - 16
                spacing: Colors.metrics.spacing16

                Card {
                    Layout.fillWidth: true
                    title: "Capabilities"

                    Repeater {
                        model: App.capabilities

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8

                            StatusDot { state: modelData.ok ? "ok" : "down" }
                            Text {
                                text: modelData.name
                                color: Colors.colors.textPrimary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                Layout.fillWidth: true
                            }
                            Text {
                                text: modelData.detail
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                elide: Text.ElideRight
                                Layout.maximumWidth: 220
                            }
                        }
                    }
                }

                Card {
                    Layout.fillWidth: true
                    title: "Self-test"
                    subtitle: "Capture → OCR → translate, one pass"

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        StatusDot {
                            state: App.selfTest.capture
                                   ? (App.selfTest.capture.ok ? "ok" : "down") : "idle"
                        }
                        Text {
                            text: "Capture"
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            Layout.fillWidth: true
                        }
                        Text {
                            text: App.selfTest.capture
                                  ? App.selfTest.capture.detail : "not run"
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            elide: Text.ElideRight
                            Layout.maximumWidth: 260
                        }
                        Text {
                            text: App.selfTest.capture
                                  ? App.selfTest.capture.ms + " ms" : ""
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        StatusDot {
                            state: App.selfTest.ocr
                                   ? (App.selfTest.ocr.ok ? "ok" : "down") : "idle"
                        }
                        Text {
                            text: "OCR"
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            Layout.fillWidth: true
                        }
                        Text {
                            text: App.selfTest.ocr
                                  ? App.selfTest.ocr.detail : "not run"
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            elide: Text.ElideRight
                            Layout.maximumWidth: 260
                        }
                        Text {
                            text: App.selfTest.ocr
                                  ? App.selfTest.ocr.ms + " ms" : ""
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        StatusDot {
                            state: App.selfTest.translate
                                   ? (App.selfTest.translate.ok ? "ok" : "down") : "idle"
                        }
                        Text {
                            text: "Translate"
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            Layout.fillWidth: true
                        }
                        Text {
                            text: App.selfTest.translate
                                  ? App.selfTest.translate.detail : "not run"
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            elide: Text.ElideRight
                            Layout.maximumWidth: 260
                        }
                        Text {
                            text: App.selfTest.translate
                                  ? App.selfTest.translate.ms + " ms" : ""
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                        }
                    }
                }

                Card {
                    Layout.fillWidth: true
                    title: "Providers"

                    Repeater {
                        model: App.providers

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8

                            ProviderRow {
                                Layout.fillWidth: true
                                display: model.display
                                status: model.status
                                detail: model.detail
                            }
                            AppButton {
                                text: "Test"
                                variant: "ghost"
                                onClicked: App.testProvider(model.name)
                            }
                        }
                    }
                }

                Card {
                    Layout.fillWidth: true
                    title: "Report"

                    TextArea {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 260
                        readOnly: true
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
