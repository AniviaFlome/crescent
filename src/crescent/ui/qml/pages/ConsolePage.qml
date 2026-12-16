import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/console"

Item {
    id: page
    objectName: "livePage"

    readonly property bool wide: page.width >= 1000
    readonly property bool activeWork: App.busy && (App.stage === "ocr" || App.stage === "translate" || App.stage === "settling" || !App.running)
    Accessible.name: qsTr("Console")
    Keys.onEscapePressed: function(event) {
        if (translationCard.liveEditing) {
            translationCard.cancelLiveEdit()
            event.accepted = true
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // -- fixed session control bar ------------------------------------
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Colors.metrics.sessionBarHeight
            color: Colors.colors.mantle

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: Colors.colors.border
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                spacing: 8

                StatusDot {
                    state: App.running ? "ok" : (App.busy ? "active" : "idle")
                }

                AppButton {
                    objectName: "startCaptureButton"
                    compact: true
                    text: App.running ? qsTr("Pause") : qsTr("Start translating")
                    iconName: App.running ? "pause" : "play"
                    variant: App.running ? "danger" : "primary"
                    onClicked: App.togglePause()
                }
                AppButton {
                    objectName: "captureOnceButton"
                    compact: true
                    text: qsTr("Capture once")
                    iconName: "scan"
                    onClicked: App.ocrOnce()
                }
                AppButton {
                    objectName: "pickRegionButton"
                    compact: true
                    text: App.portalPinned && App.portalSourceType === "window"
                          ? qsTr("Pick window part") : qsTr("Pick region")
                    iconName: "crop"
                    variant: "ghost"
                    onClicked: App.pickRegion()
                }
                IconButton {
                    id: moreButton
                    objectName: "moreActionsButton"
                    iconName: "ellipsis"
                    tooltip: qsTr("More translation actions")
                    implicitWidth: 30
                    implicitHeight: 30
                    iconSize: 15
                    onClicked: moreMenu.popup(moreButton, 0, moreButton.height + 4)
                }

                AppMenu {
                    id: moreMenu
                    AppMenuItem { text: qsTr("Quick translate…"); onTriggered: App.openQuickTranslate() }
                    MenuSeparator {}
                    AppMenuItem { text: qsTr("Translate clipboard"); onTriggered: App.readClipboard() }
                    AppMenuItem { text: qsTr("Translate file…"); onTriggered: App.translateFileDialog() }
                    AppMenuItem { text: qsTr("Open image…"); onTriggered: App.translateImageDialog() }
                    AppMenuItem { text: qsTr("Translate screen area…"); onTriggered: App.translateRegionDialog() }
                    MenuSeparator {}
                    AppMenuItem { text: qsTr("Auto-detect text region"); onTriggered: App.autoDetectRegion() }
                    AppMenuItem { text: qsTr("Pin window…"); onTriggered: App.selectPortalWindow() }
                    AppMenuItem { text: qsTr("Pin monitor…"); onTriggered: App.selectPortalMonitor() }
                    AppMenuItem {
                        text: App.portalPinned
                              ? (qsTr("Unpin ") + (App.portalSourceTitle || App.portalSourceType || qsTr("portal")))
                              : qsTr("Unpin portal")
                        enabled: App.portalPinned
                        onTriggered: App.clearPortalSource()
                    }
                    MenuSeparator {}
                    AppMenuItem {
                        objectName: "openDictionaryPanelItem"
                        text: qsTr("Dictionary & offline…")
                        onTriggered: App.openDictionaryPanel()
                    }
                    AppMenuItem {
                        objectName: "openOverlayQuickControlsItem"
                        text: qsTr("Overlay font & position…")
                        onTriggered: App.openOverlayQuickControls()
                    }
                    AppMenuItem { text: qsTr("Add capture region…"); onTriggered: App.addExtraRegion() }
                    AppMenuItem {
                        text: qsTr("Clear extra regions: ") + App.extraRegionCount
                        enabled: App.extraRegionCount > 0
                        onTriggered: App.clearExtraRegions()
                    }
                    MenuSeparator {}
                    AppMenuItem { text: qsTr("Minimize window"); onTriggered: App.minimizeWindow() }
                }

                Rectangle {
                    implicitWidth: 1
                    implicitHeight: 18
                    color: Colors.colors.border
                    Layout.leftMargin: 2
                    Layout.rightMargin: 2
                }

 // Segmented input mode selector
                Rectangle {
                    implicitWidth: modeRow.implicitWidth + 4
                    implicitHeight: 28
                    radius: 6
                    color: Colors.colors.base
                    border.width: 1
                    border.color: Colors.colors.border

                    Row {
                        id: modeRow
                        anchors.centerIn: parent
                        spacing: 2

                        Repeater {
                            model: [
                                { id: "ocr", label: qsTr("OCR") },
                                { id: "hook", label: qsTr("Hook") },
                                { id: "clipboard", label: qsTr("Clipboard") }
                            ]
                            AbstractButton {
                                id: modeBtn
                                required property var modelData
                                readonly property bool selected: App.inputMode === modelData.id
                                implicitWidth: modeLabel.implicitWidth + 16
                                implicitHeight: 24
                                hoverEnabled: true
                                activeFocusOnTab: true
                                onClicked: App.setInputMode(modelData.id)
                                Accessible.role: Accessible.RadioButton
                                Accessible.name: qsTr("Input mode: ") + modelData.label
                                Accessible.description: selected ? qsTr("Selected input mode") : qsTr("Switch input mode to ") + modelData.label
                                Accessible.checkable: true
                                Accessible.checked: selected
                                Accessible.focusable: true

                                function activate() {
                                    modeBtn.clicked()
                                }
                                Keys.onReturnPressed: function(event) {
                                    modeBtn.activate()
                                    event.accepted = true
                                }
                                Keys.onEnterPressed: function(event) {
                                    modeBtn.activate()
                                    event.accepted = true
                                }

                                background: Rectangle {
                                    radius: 4
                                    color: modeBtn.selected ? Colors.colors.surface1
                                           : (modeBtn.hovered ? Colors.colors.cardHover : "transparent")
                                    border.width: modeBtn.visualFocus ? 2 : 0
                                    border.color: Colors.colors.accent
                                    Behavior on color {
                                        ColorAnimation {
                                            duration: Colors.motionDuration(100)
                                            easing.type: Easing.OutCubic
                                        }
                                    }
                                }
                                contentItem: Text {
                                    id: modeLabel
                                    text: modeBtn.modelData.label
                                    color: modeBtn.selected ? Colors.colors.textPrimary : Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    font.weight: modeBtn.selected ? Font.DemiBold : Font.Medium
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                    renderType: Text.NativeRendering
                                }
                            }
                        }
                    }
                }

                Item { Layout.fillWidth: true }

                AppButton {
                    text: App.overlayVisible ? qsTr("Hide overlay") : qsTr("Show overlay")
                    iconName: App.overlayVisible ? "eye-off" : "eye"
                    variant: "ghost"
                    compact: true
                    onClicked: App.toggleOverlay()
                }
                IconButton {
                    iconName: "activity"
                    tooltip: App.settings.values.live_show_pipeline ? qsTr("Hide telemetry") : qsTr("Show telemetry")
                    implicitWidth: 30
                    implicitHeight: 30
                    iconSize: 15
                    onClicked: App.settings.setValue("live_show_pipeline", !App.settings.values.live_show_pipeline)
                }
            }
        }

        // -- alerts -------------------------------------
        ConsoleAlerts {}

        // -- full-height translation-first workspace -----------------------
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 16
            spacing: 16

            // ============ PRIMARY: live translation + full-height log =====
            ColumnLayout {
                objectName: "liveLeft"
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 14

                ConsoleTranslationCard {
                    id: translationCard
                    activeWork: page.activeWork
                }

                // Full-height Session Log
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 8

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Text {
                            text: qsTr("Session log")
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            font.weight: Font.DemiBold
                        }
                        Text {
                            text: App.recentHistory.count + qsTr(" lines")
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontMicro
                        }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            text: qsTr("History")
                            iconName: "history"
                            variant: "ghost"
                            compact: true
                            onClicked: App.setCurrentPage(2)
                        }
                        AppButton {
                            text: qsTr("Clear")
                            variant: "ghost"
                            compact: true
                            enabled: App.contextCount > 0 || recentList.count > 0
                            ToolTip.visible: hovered
                            ToolTip.delay: 400
                            ToolTip.text: qsTr("Clears the session log and resets LLM dialogue context")
                            onClicked: App.clearContext()
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        radius: Colors.metrics.radiusMd
                        color: Colors.colors.mantle
                        border.width: 1
                        border.color: Colors.colors.border

                        Text {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 32, 360)
                            visible: recentList.count === 0
                            horizontalAlignment: Text.AlignHCenter
                            text: qsTr("Translated dialogue collects here. Your full transcript is saved in History.")
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                        }

                        ListView {
                            id: recentList
                            objectName: "recentLinesList"
                            property bool followEnd: true
                            anchors.fill: parent
                            anchors.margins: 6
                            visible: count > 0
                            clip: true
                            spacing: 0
                            focus: false
                            activeFocusOnTab: true
                            keyNavigationEnabled: true
                            Accessible.role: Accessible.List
                            Accessible.name: qsTr("Session log")
                            Accessible.description: qsTr("Use up and down arrows to select a line; Enter or Space copies it")
                            Keys.onUpPressed: function(event) {
                                if (recentList.currentIndex > 0)
                                    recentList.currentIndex--
                                else if (recentList.currentIndex < 0 && recentList.count > 0)
                                    recentList.currentIndex = 0
                                event.accepted = true
                            }
                            Keys.onDownPressed: function(event) {
                                if (recentList.currentIndex < recentList.count - 1)
                                    recentList.currentIndex++
                                else if (recentList.currentIndex < 0 && recentList.count > 0)
                                    recentList.currentIndex = 0
                                event.accepted = true
                            }
                            Keys.onReturnPressed: function(event) {
                                var entry = App.recentHistory.entryAt(recentList.currentIndex)
                                if (entry && entry.dst !== undefined)
                                    App.copyText(entry.dst)
                                event.accepted = true
                            }
                            Keys.onEnterPressed: function(event) {
                                var entry = App.recentHistory.entryAt(recentList.currentIndex)
                                if (entry && entry.dst !== undefined)
                                    App.copyText(entry.dst)
                                event.accepted = true
                            }
                            Keys.onSpacePressed: function(event) {
                                var entry = App.recentHistory.entryAt(recentList.currentIndex)
                                if (entry && entry.dst !== undefined)
                                    App.copyText(entry.dst)
                                event.accepted = true
                            }
                            model: App.recentHistory
                            onContentYChanged: {
                                if (moving)
                                    followEnd = atYEnd
                            }
                            onMovementEnded: followEnd = atYEnd
                            ScrollBar.vertical: AppScrollBar {
                                thumbColor: Colors.colors.accent
                            }

                            delegate: ItemDelegate {
                                implicitWidth: recentList.width
                                implicitHeight: 30
                                topPadding: 0
                                bottomPadding: 0
                                leftPadding: 8
                                rightPadding: 12
                                activeFocusOnTab: true
                                Accessible.role: Accessible.ListItem
                                Accessible.name: model.dst
                                Accessible.description: (model.src ? qsTr("Source: ") + model.src + ". " : "") + qsTr("Copy translation")
                                Accessible.checkable: true
                                Accessible.checked: recentList.currentIndex === index
                                Accessible.focusable: true
                                onClicked: {
                                    recentList.currentIndex = index
                                    App.copyText(model.dst)
                                }
                                Keys.onReturnPressed: function(event) {
                                    recentList.currentIndex = index
                                    App.copyText(model.dst)
                                    event.accepted = true
                                }
                                Keys.onEnterPressed: function(event) {
                                    recentList.currentIndex = index
                                    App.copyText(model.dst)
                                    event.accepted = true
                                }
                                ToolTip.visible: hovered
                                ToolTip.delay: 350
                                ToolTip.text: (model.src ? model.src + qsTr("\n") : "") + model.dst + qsTr("\nClick to copy")

                                contentItem: RowLayout {
                                    spacing: 10

                                    Text {
                                        text: model.time
                                        color: Colors.colors.textMuted
                                        font.family: Colors.monoFamily
                                        font.pixelSize: Colors.metrics.fontMicro
                                        renderType: Text.NativeRendering
                                        Layout.alignment: Qt.AlignVCenter
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        text: model.dst
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontSmall
                                        elide: Text.ElideRight
                                        Layout.alignment: Qt.AlignVCenter
                                    }
                                    Text {
                                        visible: model.latency > 0
                                        text: model.latency + qsTr(" ms")
                                        color: model.latency > 2000 ? Colors.colors.warning : Colors.colors.textMuted
                                        font.family: Colors.monoFamily
                                        font.pixelSize: Colors.metrics.fontMicro
                                        renderType: Text.NativeRendering
                                        Layout.alignment: Qt.AlignVCenter
                                    }
                                }

                                background: Rectangle {
                                    radius: 4
                                    color: parent.hovered || recentList.currentIndex === index
                                           ? Colors.colors.cardHover : "transparent"
                                    border.width: (parent.activeFocus || (recentList.activeFocus
                                                   && recentList.currentIndex === index)) ? 2 : 0
                                    border.color: Colors.colors.accent
                                    Behavior on color {
                                        ColorAnimation {
                                            duration: Colors.motionDuration(100)
                                            easing.type: Easing.OutCubic
                                        }
                                    }
                                    Rectangle {
                                        anchors.bottom: parent.bottom
                                        width: parent.width
                                        height: 1
                                        visible: index < recentList.count - 1
                                        color: Colors.colors.divider
                                    }
                                }
                            }

                            onCountChanged: {
                                if (followEnd)
                                    Qt.callLater(function() { recentList.positionViewAtEnd() })
                            }
                            Component.onCompleted: positionViewAtEnd()
                        }
                    }
                }
            }

            // ============ COMPANION RAIL: source + quiet telemetry ========
            ColumnLayout {
                objectName: "liveRight"
                visible: page.wide
                Layout.preferredWidth: 340
                Layout.maximumWidth: 340
                Layout.fillHeight: true
                spacing: 12

                ConsoleSourceCard {}

                // Applied provider chain
                ConsoleActiveChainCard {}

                ConsoleTelemetry {
                    activeWork: page.activeWork
                }

                Item { Layout.fillHeight: true }
            }
        }
    }

    Popup {
        id: overlayQuickPopup
        objectName: "overlayQuickControlsPopup"
        visible: App.overlayQuickControlsVisible
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(420, page.width - 32)
        padding: 14
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: overlayQuickCloseButton.forceActiveFocus(Qt.TabFocusReason)

        onClosed: {
            if (App.overlayQuickControlsVisible)
                App.closeOverlayQuickControls()
        }

        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.borderStrong
            Accessible.role: Accessible.Dialog
            Accessible.name: qsTr("Overlay quick controls")
            Accessible.description: qsTr("Adjust overlay font size and position; Escape closes")
        }

        contentItem: ColumnLayout {
            width: overlayQuickPopup.availableWidth
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: qsTr("Overlay quick controls")
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontTitle3
                    font.weight: Font.DemiBold
                }
                IconButton {
                    id: overlayQuickCloseButton
                    objectName: "overlayQuickControlsCloseButton"
                    iconName: "x"
                    tooltip: qsTr("Close overlay quick controls")
                    onClicked: App.closeOverlayQuickControls()
                }
            }

            OverlayQuickControls {
                id: consoleOverlayQuickControls
                objectName: "consoleOverlayQuickControls"
                objectNamePrefix: "consoleOverlay"
                Layout.fillWidth: true
            }
        }
    }
}
