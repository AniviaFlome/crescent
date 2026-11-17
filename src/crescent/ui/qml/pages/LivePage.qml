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
        spacing: 16

        PageHeader {
            title: "Translation workspace"
            subtitle: "Read your game. Stay in the moment."

            AppButton {
                objectName: "captureOnceButton"
                text: App.busy ? "Reading…" : "Capture once"
                iconName: "scan"
                enabled: !App.busy
                onClicked: App.ocrOnce()
            }
            AppButton {
                objectName: "startCaptureButton"
                text: App.running ? "Pause" : "Start translating"
                iconName: App.running ? "pause" : "play"
                variant: "primary"
                onClicked: App.togglePause()
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: sessionControls.implicitHeight + 20
            radius: Colors.metrics.radiusMd
            color: Colors.colors.sidebarBg
            border.width: 1
            border.color: Colors.colors.border

            RowLayout {
                id: sessionControls
                anchors.fill: parent
                anchors.margins: 10
                spacing: 12
                IconImage { name: "layers"; size: 16; color: Colors.colors.textSecondary }
                AppComboBox {
                    objectName: "liveProfileSelector"
                    Layout.preferredWidth: 160
                    model: App.profiles.names
                    currentIndex: Math.max(0, model.indexOf(App.activeProfile))
                    onActivated: App.switchProfile(model[currentIndex])
                    Accessible.name: "Active profile"
                }
                Text {
                    Layout.fillWidth: true
                    text: App.regionValid ? (App.regionText + (App.regionWindowLocal ? " · window part" : "")) : "No capture region selected"
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    elide: Text.ElideRight
                }
                AppButton {
                    objectName: "pickRegionButton"
                    text: App.portalPinned && App.portalSourceType === "window" ? "Pick window part" : "Pick region"
                    iconName: "crop"
                    variant: "ghost"
                    onClicked: App.pickRegion()
                }
                IconButton {
                    id: moreButton
                    iconName: "ellipsis"
                    tooltip: "More translation actions"
                    onClicked: moreMenu.popup(moreButton, 0, moreButton.height)
                    AppMenu {
                        id: moreMenu
                        AppMenuItem { text: "Translate clipboard"; onTriggered: App.readClipboard() }
                        AppMenuItem { text: "Translate file…"; onTriggered: App.translateFileDialog() }
                        AppMenuItem { text: "Auto-detect text region"; onTriggered: App.autoDetectRegion() }
                        AppMenuItem { text: "Pin window…"; onTriggered: App.selectPortalWindow() }
                        AppMenuItem { text: "Pin monitor…"; onTriggered: App.selectPortalMonitor() }
                        AppMenuItem {
                            text: App.portalPinned ? ("Unpin " + (App.portalSourceTitle || App.portalSourceType || "portal")) : "Unpin portal"
                            enabled: App.portalPinned
                            onTriggered: App.clearPortalSource()
                        }
                        AppMenuItem { text: "Add capture region…"; onTriggered: App.addExtraRegion() }
                        AppMenuItem {
                            text: "Clear extra regions (" + App.extraRegionCount + ")"
                            enabled: App.extraRegionCount > 0
                            onTriggered: App.clearExtraRegions()
                        }
                    }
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
            contentWidth: availableWidth
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical: AppScrollBar {}

            ColumnLayout {
                width: liveScroll.availableWidth
                spacing: 16

                OnboardingCard {
                    Layout.fillWidth: true
                    visible: App.onboardingVisible
                }

                GridLayout {
                    id: workspace
                    Layout.fillWidth: true
                    columns: width >= 740 ? 2 : 1
                    columnSpacing: 16
                    rowSpacing: 16

                    ColumnLayout {
                        objectName: "liveLeft"
                        Layout.fillWidth: true
                        Layout.preferredWidth: 520
                        Layout.minimumWidth: 0
                        Layout.alignment: Qt.AlignTop
                        spacing: 16

                        Card {
                            objectName: "translationCard"
                            Layout.fillWidth: true
                            padding: 20
                            cardColor: Colors.colors.sidebarBg

                            RowLayout {
                                Layout.fillWidth: true
                                StatusDot { state: App.busy ? "active" : (App.lastDst ? "ok" : "idle") }
                                Text {
                                    Layout.fillWidth: true
                                    text: App.busy ? "WORKING · " + App.stage.toUpperCase() : "LIVE TRANSLATION"
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    font.letterSpacing: 1.2
                                    font.weight: Font.DemiBold
                                }
                                IconButton {
                                    tooltip: "Copy translation"
                                    iconName: "copy"
                                    enabled: App.lastDst !== ""
                                    onClicked: App.copyText(App.lastDst)
                                }
                            }

                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.topMargin: 24
                                Layout.bottomMargin: 24
                                visible: !App.lastSrc && !App.lastDst
                                spacing: 12
                                IconImage {
                                    name: "languages"
                                    size: 36
                                    color: Colors.colors.accent
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: App.regionValid ? "Ready when you are" : "Your next adventure, translated."
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontTitle1
                                    font.weight: Font.DemiBold
                                    wrapMode: Text.Wrap
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: App.regionValid
                                        ? "Capture a line with F8, or start translating automatically as dialogue changes."
                                        : "Pick the dialogue region on your screen, then capture a line. Your translation will appear here."
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontBody
                                    wrapMode: Text.Wrap
                                }
                                AppButton {
                                    text: App.regionValid ? "Capture first line" : "Choose dialogue region"
                                    iconName: App.regionValid ? "scan" : "crop"
                                    enabled: !App.busy
                                    onClicked: App.regionValid ? App.ocrOnce() : App.pickRegion()
                                }
                            }

                            Text {
                                visible: App.lastSrc !== "" && App.settings.values.live_show_source
                                text: "SOURCE" + (App.lastSrcLang ? " · " + App.lastSrcLang.toUpperCase() : "")
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                font.letterSpacing: 1
                            }
                            TextArea {
                                objectName: "liveSourceText"
                                Layout.fillWidth: true
                                visible: App.lastSrc !== "" && App.settings.values.live_show_source
                                text: App.lastSrc
                                textFormat: TextEdit.PlainText
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                padding: 0
                                color: Colors.colors.textSecondary
                                selectionColor: Colors.colors.accent
                                selectedTextColor: Colors.colors.onAccent
                                font.family: Colors.fontFamily
                                font.pixelSize: App.settings.values.live_src_pt
                                background: null
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 1
                                visible: App.lastSrc !== "" && App.settings.values.live_show_source
                                color: Colors.colors.border
                            }
                            TextArea {
                                objectName: "liveTranslationText"
                                Layout.fillWidth: true
                                visible: App.lastDst !== ""
                                text: App.lastDst
                                textFormat: TextEdit.PlainText
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                padding: 0
                                color: Colors.colors.textPrimary
                                selectionColor: Colors.colors.accent
                                selectedTextColor: Colors.colors.onAccent
                                font.family: Colors.fontFamily
                                font.pixelSize: App.settings.values.live_translation_pt
                                font.weight: Font.Medium
                                background: null
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: App.lastProvider !== "" && App.settings.values.live_show_meta
                                text: App.lastProvider + "  ·  " + App.lastLatencyMs + " ms"
                                      + (App.ocrEngine ? "  ·  OCR " + Math.round(App.lastConfidence * 100) + "%" : "")
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                wrapMode: Text.Wrap
                            }
                        }

                        Card {
                            objectName: "recentCard"
                            Layout.fillWidth: true
                            title: "Recent lines"
                            subtitle: App.contextCount + " context lines available to local models"

                            Text {
                                Layout.fillWidth: true
                                visible: recentList.count === 0
                                text: "Translated dialogue will collect here. Your full transcript is saved in History."
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                wrapMode: Text.Wrap
                            }
                            ListView {
                                id: recentList
                                objectName: "recentLinesList"
                                Layout.fillWidth: true
                                Layout.preferredHeight: Math.min(144, contentHeight)
                                visible: count > 0
                                clip: true
                                spacing: 4
                                model: App.recentHistory
                                ScrollBar.vertical: AppScrollBar {}
                                delegate: ItemDelegate {
                                    width: ListView.view.width
                                    implicitHeight: 40
                                    onClicked: App.copyText(model.dst)
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Click to copy translation"
                                    contentItem: ColumnLayout {
                                        spacing: 2
                                        Text {
                                            Layout.fillWidth: true
                                            text: model.dst
                                            color: Colors.colors.textPrimary
                                            font.family: Colors.fontFamily
                                            font.pixelSize: Colors.metrics.fontSmall
                                            elide: Text.ElideRight
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: model.src
                                            color: Colors.colors.textMuted
                                            font.family: Colors.fontFamily
                                            font.pixelSize: Colors.metrics.fontCaption
                                            elide: Text.ElideRight
                                        }
                                    }
                                    background: Rectangle {
                                        radius: 4
                                        color: parent.hovered ? Colors.colors.cardHover : "transparent"
                                    }
                                }
                                onCountChanged: Qt.callLater(function() { recentList.positionViewAtEnd() })
                                Component.onCompleted: positionViewAtEnd()
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                AppButton {
                                    text: "Open history"
                                    iconName: "history"
                                    variant: "ghost"
                                    onClicked: App.setCurrentPage(2)
                                }
                                Item { Layout.fillWidth: true }
                                AppButton {
                                    text: "Clear context"
                                    variant: "ghost"
                                    enabled: App.contextCount > 0 || recentList.count > 0
                                    onClicked: App.clearContext()
                                }
                            }
                        }
                    }

                    ColumnLayout {
                        objectName: "liveRight"
                        Layout.fillWidth: true
                        Layout.preferredWidth: 300
                        Layout.minimumWidth: 0
                        Layout.maximumWidth: workspace.columns === 2 ? 340 : Infinity
                        Layout.alignment: Qt.AlignTop
                        spacing: 16

                        Card {
                            objectName: "previewCard"
                            Layout.fillWidth: true
                            visible: App.settings.values.live_show_preview
                            title: "Capture source"
                            subtitle: App.regionValid ? App.regionText : "Select the text, not the whole screen"
                            CapturePreview {
                                Layout.fillWidth: true
                                Layout.preferredHeight: 140
                                sourceWidth: App.captureWidth
                                sourceHeight: App.captureHeight
                                boxes: App.ocrBoxes
                                showBoxes: App.settings.values.show_ocr_boxes
                                revision: App.lastCaptureRevision
                                placeholder: App.regionValid ? "Capture a line to preview" : "No region selected"
                            }
                            Text {
                                Layout.fillWidth: true
                                visible: App.extraRegionCount > 0 || App.hookAttached || App.portalPinned
                                text: App.portalPinned ? ("Portal pinned: " + (App.portalSourceTitle || App.portalSourceType || "window")) : (App.hookAttached ? "Hook: " + App.hookStatusText : App.extraRegionCount + " extra capture regions")
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                wrapMode: Text.Wrap
                            }
                            AppButton {
                                Layout.fillWidth: true
                                text: App.overlayVisible ? "Hide translation overlay" : "Show translation overlay"
                                iconName: App.overlayVisible ? "eye-off" : "eye"
                                onClicked: App.toggleOverlay()
                            }
                        }

                        Card {
                            objectName: "pipelineCard"
                            Layout.fillWidth: true
                            visible: App.settings.values.live_show_pipeline
                            title: "Pipeline"
                            PipelineRow {
                                name: "Capture"
                                backend: App.captureBackend || "Waiting"
                                state: App.stage === "capture" ? "active" : (App.captureBackend ? "ok" : "idle")
                            }
                            PipelineRow {
                                name: "Read text"
                                backend: App.ocrEngine || "Waiting"
                                state: App.stage === "ocr" ? "active" : (App.ocrEngine ? "ok" : "idle")
                            }
                            PipelineRow {
                                name: "Translate"
                                backend: App.lastProvider || "Waiting"
                                state: App.stage === "translate" ? "active" : (App.lastProvider ? "ok" : "idle")
                            }
                            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Colors.colors.border }
                            Repeater {
                                model: App.providers
                                ProviderRow {
                                    Layout.fillWidth: true
                                    display: model.display
                                    status: model.status
                                    detail: model.detail
                                }
                            }
                            AppButton {
                                text: "Configure providers"
                                variant: "ghost"
                                iconName: "sliders-horizontal"
                                onClicked: { App.setSettingsPage(3); App.setCurrentPage(3) }
                            }
                        }

                        Banner {
                            Layout.fillWidth: true
                            visible: App.overlayOverlapsRegion
                            text: "The overlay covers your capture region and may read its own text. Move it in Overlay settings."
                            tone: "warning"
                            actionText: "Overlay settings"
                            onActionClicked: { App.setSettingsPage(4); App.setCurrentPage(3) }
                        }

                        Banner {
                            Layout.fillWidth: true
                            visible: App.captureOverlapsApp
                            text: "The capture region covers Crescent itself — you're OCR'ing the app's own text. Move it onto the game."
                            tone: "danger"
                            actionText: "Pick region"
                            onActionClicked: App.pickRegion()
                        }
                    }
                }
            }
        }
    }
}
