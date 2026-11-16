import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page
    objectName: "livePage"

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing24
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "Live"
            subtitle: App.running
                      ? "Capturing · " + (App.captureBackend || "waiting")
                      : "Paused — F8 still does a single pass"

            AppComboBox {
                Layout.preferredWidth: 180
                model: App.profiles.names
                currentIndex: Math.max(0, model.indexOf(App.activeProfile))
                onActivated: App.switchProfile(model[currentIndex])
            }
            AppButton {
                text: App.running ? "Pause" : "Resume"
                iconName: App.running ? "pause" : "play"
                variant: "secondary"
                onClicked: App.togglePause()
            }
            AppButton {
                text: "OCR once"
                iconName: "scan"
                variant: "primary"
                onClicked: App.ocrOnce()
            }
            AppButton {
                text: "Clipboard"
                iconName: "clipboard"
                variant: "secondary"
                onClicked: App.readClipboard()
            }
            AppButton {
                text: "File"
                iconName: "file-text"
                variant: "secondary"
                onClicked: App.translateFileDialog()
            }
            AppButton {
                text: App.overlayVisible ? "Hide overlay" : "Show overlay"
                iconName: App.overlayVisible ? "eye-off" : "eye"
                variant: "ghost"
                onClicked: App.toggleOverlay()
            }
        }

        Banner {
            Layout.fillWidth: true
            visible: App.errorText !== ""
            text: App.errorText
            tone: "danger"
            actionText: "Dismiss"
            onActionClicked: App.clearError()
        }

        ScrollView {
            id: liveScroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            ScrollBar.vertical: AppScrollBar {}

            ColumnLayout {
                width: liveScroll.width - 16
                spacing: Colors.metrics.spacing16

                OnboardingCard {
                    Layout.fillWidth: true
                    visible: App.onboardingVisible
                }

                RowLayout {
                    objectName: "liveRow"
                    Layout.fillWidth: true
                    spacing: Colors.metrics.spacing16

                    ColumnLayout {
                        objectName: "liveLeft"
                        Layout.fillWidth: true
                        Layout.preferredWidth: 520
                        Layout.minimumWidth: 360
                        spacing: Colors.metrics.spacing16

                        Card {
                            objectName: "translationCard"
                            Layout.fillWidth: true
                            title: "Now translating"
                            subtitle: App.lastProvider
                                      ? App.lastProvider + " · " + App.lastLatencyMs + " ms · OCR "
                                        + Math.round(App.lastConfidence * 100) + "%"
                                      : "Waiting for text"

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: Colors.metrics.spacing8

                                Text {
                                    text: App.lastSrc || "—"
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontBody
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 2
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: App.lastDst || (App.regionValid
                                                          ? "Waiting for text…"
                                                          : "Pick a region to start")
                                    color: App.lastDst ? Colors.colors.textPrimary : Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: 22
                                    font.weight: Font.Medium
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 6
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Colors.metrics.spacing8

                                    Badge {
                                        visible: App.lastProvider !== ""
                                        text: App.lastProvider
                                        tone: "accent"
                                    }
                                    Text {
                                        text: App.lastLatencyMs ? App.lastLatencyMs + " ms" : ""
                                        color: Colors.colors.textMuted
                                        font.family: Colors.monoFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                    }
                                    Text {
                                        text: App.lastConfidence
                                              ? "OCR " + Math.round(App.lastConfidence * 100) + "%"
                                              : ""
                                        color: Colors.colors.textMuted
                                        font.family: Colors.monoFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                    }
                                    Item { Layout.fillWidth: true }
                                    AppButton {
                                        text: "Speak"
                                        iconName: "volume-2"
                                        variant: "ghost"
                                        enabled: App.lastDst !== ""
                                        onClicked: App.speakCurrent()
                                    }
                                    AppButton {
                                        text: "Dict"
                                        iconName: "book-open"
                                        variant: "ghost"
                                        enabled: App.lastSrc !== ""
                                        onClicked: App.lookupWord("")
                                    }
                                    AppButton {
                                        text: "Anki"
                                        iconName: "plus"
                                        variant: "ghost"
                                        enabled: App.lastDst !== ""
                                        onClicked: App.sendToAnki()
                                    }
                                    AppButton {
                                        text: "Copy"
                                        iconName: "copy"
                                        variant: "ghost"
                                        enabled: App.lastDst !== ""
                                        onClicked: App.copyText(App.lastDst)
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 4
                                    visible: App.dictResults.length > 0
                                    Repeater {
                                        model: App.dictResults
                                        Text {
                                            text: (modelData.word || "") + (modelData.reading ? (" [" + modelData.reading + "]") : "") + ": " + (modelData.meanings || []).join(" / ")
                                            color: Colors.colors.textSecondary
                                            font.family: Colors.fontFamily
                                            font.pixelSize: Colors.metrics.fontCaption
                                            wrapMode: Text.Wrap
                                            Layout.fillWidth: true
                                        }
                                    }
                                }
                            }
                        }

                        Card {
                            objectName: "previewCard"
                            Layout.fillWidth: true
                            title: "Capture preview"
                            subtitle: App.regionText

                            CapturePreview {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 190
                                sourceWidth: App.captureWidth
                                sourceHeight: App.captureHeight
                                boxes: App.ocrBoxes
                                showBoxes: App.settings.values.show_ocr_boxes
                                revision: App.lastCaptureRevision
                                placeholder: "Pick a region to see what Crescent reads"
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Colors.metrics.spacing8

                                AppButton {
                                    text: "Pick region"
                                    iconName: "crop"
                                    onClicked: App.pickRegion()
                                }
                                AppButton {
                                    text: "Auto-detect"
                                    iconName: "crosshair"
                                    onClicked: App.autoDetectRegion()
                                }
                                AppButton {
                                    text: App.extraRegionCount > 0 ? ("+ Region (" + App.extraRegionCount + ")") : "+ Region"
                                    iconName: "plus"
                                    variant: "secondary"
                                    onClicked: App.addExtraRegion()
                                }
                                Item { Layout.fillWidth: true }
                                AppButton {
                                    text: "Test"
                                    iconName: "zap"
                                    onClicked: App.testCapture()
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Colors.metrics.spacing8
                                visible: App.extraRegionCount > 0
                                Text {
                                    text: App.extraRegionCount + " extra region(s) — all are OCR'd and joined"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    Layout.fillWidth: true
                                }
                                AppButton {
                                    text: "Clear"
                                    variant: "ghost"
                                    onClicked: App.clearExtraRegions()
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Colors.metrics.spacing8
                                AppButton {
                                    text: "Portal"
                                    iconName: "monitor"
                                    onClicked: App.selectPortal()
                                }
                                Item { Layout.fillWidth: true }
                                Text {
                                    text: App.hookStatusText
                                    color: Colors.colors.textMuted
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                            }
                        }

                        Card {
                            objectName: "recentCard"
                            Layout.fillWidth: true
                            title: "Recent context"
                            subtitle: "Sent to local models · " + App.contextCount + "/"
                                      + App.settings.values.context_lines

                            ListView {
                                id: recentList
                                Layout.fillWidth: true
                                Layout.preferredHeight: 96
                                clip: true
                                spacing: 2
                                model: App.historyModel

                                delegate: Text {
                                    width: ListView.view.width
                                    text: model.src + "   →   " + model.dst
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    elide: Text.ElideRight
                                }

                                onCountChanged: positionViewAtEnd()
                                Component.onCompleted: positionViewAtEnd()
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Item { Layout.fillWidth: true }
                                AppButton {
                                    text: "Compare all"
                                    iconName: "layers"
                                    variant: "ghost"
                                    enabled: App.lastSrc !== ""
                                    onClicked: App.compareAllProviders()
                                }
                                AppButton {
                                    text: "Clear context"
                                    variant: "ghost"
                                    onClicked: App.clearContext()
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                visible: App.allTranslations.length > 0
                                Repeater {
                                    model: App.allTranslations
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        Badge {
                                            text: modelData.provider
                                            tone: "accent"
                                        }
                                        Text {
                                            text: modelData.text
                                            color: Colors.colors.textSecondary
                                            font.family: Colors.fontFamily
                                            font.pixelSize: Colors.metrics.fontCaption
                                            wrapMode: Text.Wrap
                                            elide: Text.ElideRight
                                            maximumLineCount: 3
                                            Layout.fillWidth: true
                                        }
                                    }
                                }
                            }
                        }
                    }

                    ColumnLayout {
                        objectName: "liveRight"
                        Layout.preferredWidth: 280
                        Layout.maximumWidth: 320
                        Layout.fillWidth: false
                        Layout.alignment: Qt.AlignTop
                        spacing: Colors.metrics.spacing16

                        Card {
                            objectName: "pipelineCard"
                            Layout.fillWidth: true
                            title: "Pipeline"

                            PipelineRow {
                                name: "Capture"
                                backend: App.captureBackend || "—"
                                state: App.stage === "capture" ? "active"
                                     : (App.captureBackend ? "ok" : "idle")
                            }
                            PipelineRow {
                                name: "OCR"
                                backend: App.ocrEngine || "—"
                                state: App.stage === "ocr" ? "active"
                                     : (App.ocrEngine ? "ok" : "idle")
                            }
                            PipelineRow {
                                name: "Translate"
                                backend: App.lastProvider || "—"
                                state: App.stage === "translate" ? "active"
                                     : (App.lastProvider ? "ok" : "idle")
                                time: App.lastLatencyMs ? App.lastLatencyMs + " ms" : ""
                            }
                            PipelineRow {
                                name: "Overlay"
                                backend: App.overlayBackend
                                state: App.overlayBackend !== "none" ? "ok" : "down"
                            }
                        }

                        Card {
                            objectName: "providersCard"
                            Layout.fillWidth: true
                            title: "Providers"

                            Repeater {
                                model: App.providers

                                ProviderRow {
                                    Layout.fillWidth: true
                                    display: model.display
                                    status: model.status
                                    detail: model.detail
                                }
                            }

                            Text {
                                visible: App.providers.count === 0
                                text: "No providers configured"
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                            }

                            AppButton {
                                text: "Configure"
                                iconName: "settings"
                                variant: "ghost"
                                onClicked: {
                                    App.setCurrentPage(3)
                                    App.setSettingsPage(3)
                                }
                            }
                        }

                        Card {
                            Layout.fillWidth: true
                            visible: App.overlayOverlapsRegion
                            title: "Overlay overlap"
                            subtitle: "The overlay may cover the capture region and read its own text."

                            AppButton {
                                text: "Move above region"
                                variant: "secondary"
                                onClicked: {
                                    App.settings.setValue("overlay_anchor", "above")
                                    App.saveSettings()
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
