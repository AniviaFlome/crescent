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
            subtitle: App.running ? "Capturing" : "Off — turn On to capture (F8 works anytime)"

            AppComboBox {
                Layout.preferredWidth: 180
                Layout.alignment: Qt.AlignVCenter
                model: App.profiles.names
                currentIndex: Math.max(0, model.indexOf(App.activeProfile))
                onActivated: App.switchProfile(model[currentIndex])
            }
            AppButton {
                text: App.running ? "Off" : "On"
                iconName: "power"
                variant: "secondary"
                onClicked: App.togglePause()
            }
            AppButton {
                text: "OCR once"
                iconName: "scan"
                variant: "primary"
                onClicked: App.ocrOnce()
            }
            IconButton {
                id: moreBtn
                iconName: "ellipsis"
                tooltip: "More actions"
                onClicked: moreMenu.open()
            }
            AppMenu {
                id: moreMenu
                AppMenuItem {
                    text: App.overlayVisible ? "Hide overlay" : "Show overlay"
                    onTriggered: App.toggleOverlay()
                }
                AppMenuItem {
                    text: "Translate clipboard"
                    onTriggered: App.readClipboard()
                }
                AppMenuItem {
                    text: "Translate file…"
                    onTriggered: App.translateFileDialog()
                }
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
                                        + (App.lastSrcLang ? " · auto: " + App.lastSrcLang : "")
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
                                    font.pixelSize: Colors.metrics.fontTitle2
                                    font.weight: Font.Medium
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 6
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Colors.metrics.spacing8
                                    Text {
                                        text: App.overlayBackend === "none" ? "Overlay unavailable" : ("Overlay: " + App.overlayBackend + (App.overlayVisible ? " · shown" : " · hidden"))
                                        color: Colors.colors.textMuted
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                    }
                                    AppButton {
                                        text: "Copy"
                                        iconName: "copy"
                                        variant: "ghost"
                                        enabled: App.lastDst !== ""
                                        onClicked: App.copyText(App.lastDst)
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
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 8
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
                                    AppButton {
                                        visible: App.extraRegionCount > 0
                                        text: "Clear"
                                        variant: "ghost"
                                        onClicked: App.clearExtraRegions()
                                    }
                                    AppButton {
                                        text: "Portal"
                                        iconName: "monitor"
                                        variant: "ghost"
                                        onClicked: App.selectPortal()
                                    }
                                }
                            }
                            Text {
                                text: "Hook: " + App.hookStatusText
                                visible: App.hookStatusText !== "" && App.hookStatusText !== "detached"
                                color: Colors.colors.textMuted
                                font.family: Colors.monoFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }

                        Card {
                            objectName: "recentCard"
                            Layout.fillWidth: true
                            title: "Recent context"
                            subtitle: "Context · " + App.contextCount + "/"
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
                                spacing: 8
                                Text {
                                    text: App.historyFilter.sessionOnly ? "Session view" : "Full history view"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    Layout.fillWidth: true
                                }
                                AppButton {
                                    text: "Clear context"
                                    variant: "ghost"
                                    onClicked: App.clearContext()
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
                            title: "Status"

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
                                backend: App.overlayVisible ? "shown" : App.overlayBackend
                                state: App.overlayVisible ? "ok"
                                     : (App.overlayBackend !== "none" ? "idle" : "down")
                            }

                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 1
                                color: Colors.colors.border
                            }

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
                        }

                        Card {
                            Layout.fillWidth: true
                            visible: App.overlayOverlapsRegion
                            title: "Overlay overlap"
                            subtitle: "The overlay may cover the capture region and read its own text."

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                AppButton {
                                    text: "Move above region"
                                    variant: "secondary"
                                    onClicked: {
                                        App.settings.setValue("overlay_anchor", "above")
                                        App.saveSettings()
                                    }
                                }
                                AppButton {
                                    text: "Dismiss"
                                    variant: "ghost"
                                    onClicked: App.dismissOverlap()
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
