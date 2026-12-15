import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page
    objectName: "livePage"

    readonly property bool wide: page.width >= 1000
    readonly property var chainStats: App.stats.stageStats
    readonly property var activeChain: App.activeChain || []
    readonly property bool activeWork: App.busy && (App.stage === "ocr" || App.stage === "translate" || App.stage === "settling" || !App.running)
    readonly property bool hasReads: (App.stats.reads + App.stats.dropped) > 0
    property bool liveEditing: false
    property string liveEditError: ""
    Accessible.name: "Console"
    Keys.onEscapePressed: function(event) {
        if (page.liveEditing) {
            page.cancelLiveEdit()
            event.accepted = true
        }
    }

    function beginLiveEdit() {
        if (App.lastDst === "")
            return
        liveTranslationEdit.text = String(App.lastDst || "")
        page.liveEditError = ""
        page.liveEditing = true
        liveTranslationEdit.forceActiveFocus()
    }

    function cancelLiveEdit() {
        page.liveEditError = ""
        page.liveEditing = false
    }

    function saveLiveEdit() {
        var clean = String(liveTranslationEdit.text || "").trim()
        if (clean === "") {
            page.liveEditError = "Translation cannot be empty"
            return
        }
        if (!App.editLastTranslation(clean)) {
            page.liveEditError = App.translationOverrideError || "Could not save translation override"
            return
        }
        page.liveEditError = ""
        page.liveEditing = false
    }

    Connections {
        target: App
        function onTranslationReady() {
            if (page.liveEditing)
                page.cancelLiveEdit()
        }
    }

    function stageDisplay(stat) {
        if (!stat)
            return "—"
        if (stat.last === 0 && stat.max === 0)
            return "—"
        return stat.last + " ms"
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
                    text: App.running ? "Pause" : "Start translating"
                    iconName: App.running ? "pause" : "play"
                    variant: App.running ? "danger" : "primary"
                    onClicked: App.togglePause()
                }
                AppButton {
                    objectName: "captureOnceButton"
                    compact: true
                    text: "Capture once"
                    iconName: "scan"
                    onClicked: App.ocrOnce()
                }
                AppButton {
                    objectName: "pickRegionButton"
                    compact: true
                    text: App.portalPinned && App.portalSourceType === "window"
                          ? "Pick window part" : "Pick region"
                    iconName: "crop"
                    variant: "ghost"
                    onClicked: App.pickRegion()
                }
                IconButton {
                    id: moreButton
                    objectName: "moreActionsButton"
                    iconName: "ellipsis"
                    tooltip: "More translation actions"
                    implicitWidth: 30
                    implicitHeight: 30
                    iconSize: 15
                    onClicked: moreMenu.popup(moreButton, 0, moreButton.height + 4)
                }

                AppMenu {
                    id: moreMenu
                    AppMenuItem { text: "Quick translate…"; onTriggered: App.openQuickTranslate() }
                    MenuSeparator {}
                    AppMenuItem { text: "Translate clipboard"; onTriggered: App.readClipboard() }
                    AppMenuItem { text: "Translate file…"; onTriggered: App.translateFileDialog() }
                    AppMenuItem { text: "Open image…"; onTriggered: App.translateImageDialog() }
                    AppMenuItem { text: "Translate screen area…"; onTriggered: App.translateRegionDialog() }
                    MenuSeparator {}
                    AppMenuItem { text: "Auto-detect text region"; onTriggered: App.autoDetectRegion() }
                    AppMenuItem { text: "Pin window…"; onTriggered: App.selectPortalWindow() }
                    AppMenuItem { text: "Pin monitor…"; onTriggered: App.selectPortalMonitor() }
                    AppMenuItem {
                        text: App.portalPinned
                              ? ("Unpin " + (App.portalSourceTitle || App.portalSourceType || "portal"))
                              : "Unpin portal"
                        enabled: App.portalPinned
                        onTriggered: App.clearPortalSource()
                    }
                    MenuSeparator {}
                    AppMenuItem {
                        objectName: "openDictionaryPanelItem"
                        text: "Dictionary & offline…"
                        onTriggered: App.openDictionaryPanel()
                    }
                    AppMenuItem {
                        objectName: "openOverlayQuickControlsItem"
                        text: "Overlay font & position…"
                        onTriggered: App.openOverlayQuickControls()
                    }
                    AppMenuItem { text: "Add capture region…"; onTriggered: App.addExtraRegion() }
                    AppMenuItem {
                        text: "Clear extra regions (" + App.extraRegionCount + ")"
                        enabled: App.extraRegionCount > 0
                        onTriggered: App.clearExtraRegions()
                    }
                    MenuSeparator {}
                    AppMenuItem { text: "Minimize window"; onTriggered: App.minimizeWindow() }
                }

                Rectangle {
                    implicitWidth: 1
                    implicitHeight: 18
                    color: Colors.colors.border
                    Layout.leftMargin: 2
                    Layout.rightMargin: 2
                }

                // Segmented input mode selector (OCR | Hook | Clipboard)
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
                                { id: "ocr", label: "OCR" },
                                { id: "hook", label: "Hook" },
                                { id: "clipboard", label: "Clipboard" }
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
                                Accessible.name: "Input mode: " + modelData.label
                                Accessible.description: selected ? "Selected input mode" : "Switch input mode to " + modelData.label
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
                    text: App.overlayVisible ? "Hide overlay" : "Show overlay"
                    iconName: App.overlayVisible ? "eye-off" : "eye"
                    variant: "ghost"
                    compact: true
                    onClicked: App.toggleOverlay()
                }
                IconButton {
                    iconName: "activity"
                    tooltip: App.settings.values.live_show_pipeline ? "Hide telemetry" : "Show telemetry"
                    implicitWidth: 30
                    implicitHeight: 30
                    iconSize: 15
                    onClicked: App.settings.setValue("live_show_pipeline", !App.settings.values.live_show_pipeline)
                }
            }
        }

        // -- alerts (one gutter block) -------------------------------------
        ColumnLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.topMargin: 12
            spacing: 8
            visible: App.errorText !== ""
                     || App.overlayOverlapsRegion || App.captureOverlapsApp || App.regionStale

            Banner {
                Layout.fillWidth: true
                visible: App.errorText !== ""
                text: App.errorText
                tone: "danger"
                actionText: "Diagnostics"
                onActionClicked: App.setCurrentPage(4)
                onDismissed: App.clearError()
            }

            Banner {
                objectName: "regionStaleBanner"
                Layout.fillWidth: true
                visible: App.regionStale
                text: (App.portalPinned && App.portalSourceType === "window")
                      ? "The saved region is screen-based, but the pinned window expects window-local coordinates. Pick the window part again."
                      : "The saved region belongs to a pinned window. Pin a window, or pick a screen region again."
                tone: "warning"
                actionText: "Pick region"
                onActionClicked: App.pickRegion()
                onDismissed: App.dismissRegionStale()
            }

            Banner {
                objectName: "overlayOverlapBanner"
                Layout.fillWidth: true
                visible: App.overlayOverlapsRegion
                text: "The overlay overlaps the capture region — it may feed back into OCR."
                tone: "warning"
                actionText: "Move overlay"
                onActionClicked: App.pickOverlayPosition()
                onDismissed: App.dismissOverlap()
            }

            Banner {
                objectName: "captureOverlapAppBanner"
                Layout.fillWidth: true
                visible: App.captureOverlapsApp
                text: "The capture region covers Crescent itself — you're OCR'ing the app's own text. Move it onto the game."
                tone: "danger"
                actionText: "Pick region"
                onActionClicked: App.pickRegion()
                onDismissed: App.dismissAppOverlap()
            }
        }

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

                Card {
                    objectName: "translationCard"
                    Layout.fillWidth: true
                    padding: 16
                    cardColor: Colors.colors.mantle

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        StatusDot {
                            state: page.activeWork ? "active"
                                   : (App.running || App.lastDst ? "ok" : "idle")
                        }
                        Text {
                            Layout.fillWidth: true
                            text: page.activeWork
                                  ? "Working · " + App.stage
                                  : "Live translation"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            font.weight: Font.Medium
                        }
                        ChipLabel {
                            visible: App.running
                            text: App.ocrAutoMode === "trigger"
                                  ? ("Manual · " + (App.shortcuts.trigger || App.shortcuts.capture || "F8"))
                                  : (App.ocrAutoMode === "period" ? "Auto · Periodic" : "Auto · Analysis")
                            tone: (App.ocrAutoMode === "trigger" && !App.settings.values.global_hotkey)
                                  ? "warning" : "success"
                            mono: true
                        }
                    }

                    // Empty state
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: 16
                        Layout.bottomMargin: 16
                        visible: (!App.lastSrc || !App.settings.values.live_show_source) && !App.lastDst
                        spacing: 6

                        IconImage {
                            name: "languages"
                            size: 24
                            color: Colors.colors.accent
                        }
                        Text {
                            Layout.fillWidth: true
                            text: App.regionValid ? "Ready when you are" : "Your next adventure, translated."
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontTitle3
                            font.weight: Font.DemiBold
                            wrapMode: Text.Wrap
                        }
                        Text {
                            Layout.fillWidth: true
                            readonly property string captureHint: App.shortcuts.capture || "Capture once"
                            text: App.regionValid
                                  ? ("Press " + captureHint + " to capture a line, or start translating automatically.")
                                  : "Pick the dialogue region on your screen, then capture a line."
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                        }
                    }

                    // Scrollable translation body so long text never clips height
                    AppScrollView {
                        id: translationScroll
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.min(260, translationBody.implicitHeight)
                        visible: (App.lastSrc !== "" && App.settings.values.live_show_source) || App.lastDst !== ""
                        clip: true
                        contentWidth: availableWidth
                        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                        ScrollBar.vertical: AppScrollBar {}

                        ColumnLayout {
                            id: translationBody
                            width: translationScroll.availableWidth
                            spacing: 8

                            Text {
                                visible: App.lastSrc !== "" && App.settings.values.live_show_source
                                text: "Source" + (App.lastSrcLang ? " · " + App.lastSrcLang.toUpperCase() : "")
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                font.weight: Font.Medium
                            }
                            TextArea {
                                id: liveSourceField
                                objectName: "liveSourceText"
                                Layout.fillWidth: true
                                implicitHeight: contentHeight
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
                                visible: App.lastSrc !== "" && App.settings.values.live_show_source && App.lastDst !== ""
                                color: Colors.colors.divider
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                visible: App.lastDst !== "" && (App.lastProvider === "memory"
                                                                || page.liveEditing)
                                spacing: 6
                                ChipLabel {
                                    visible: App.lastProvider === "memory"
                                    objectName: "liveOverrideBadge"
                                    text: "TM override"
                                    tone: "accent"
                                }
                                Text {
                                    Layout.fillWidth: true
                                    visible: page.liveEditing
                                    text: "Editing current translation"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                }
                            }
                            TextArea {
                                objectName: "liveTranslationText"
                                Layout.fillWidth: true
                                implicitHeight: contentHeight
                                visible: App.lastDst !== "" && !page.liveEditing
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
                            ColumnLayout {
                                Layout.fillWidth: true
                                visible: App.lastDst !== "" && page.liveEditing
                                spacing: 6

                                AppTextArea {
                                    id: liveTranslationEdit
                                    objectName: "liveTranslationEdit"
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 92
                                    textFormat: TextEdit.PlainText
                                    placeholderText: "Edit translation…"
                                    Accessible.name: "Edit current translation"
                                    onTextChanged: {
                                        if (page.liveEditError !== "")
                                            page.liveEditError = ""
                                    }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    AppButton {
                                        objectName: "liveSaveOverrideButton"
                                        text: "Save override"
                                        iconName: "check"
                                        variant: "primary"
                                        compact: true
                                        onClicked: page.saveLiveEdit()
                                    }
                                    AppButton {
                                        objectName: "liveCancelOverrideButton"
                                        text: "Cancel"
                                        variant: "ghost"
                                        compact: true
                                        onClicked: page.cancelLiveEdit()
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "Saves a translation memory override for this source line."
                                        color: Colors.colors.textMuted
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontMicro
                                        wrapMode: Text.Wrap
                                    }
                                }
                                Text {
                                    objectName: "liveEditError"
                                    Layout.fillWidth: true
                                    visible: page.liveEditError !== ""
                                    text: page.liveEditError
                                    color: Colors.colors.warning
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    wrapMode: Text.Wrap
                                }
                            }
                        }
                    }

                    // Simultaneous multi-provider comparison results
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: App.allTranslations.length > 0
                        spacing: 6

                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 1
                            color: Colors.colors.divider
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                text: "Compare providers"
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                font.weight: Font.Medium
                            }
                            IconButton {
                                tooltip: "Hide comparison"
                                iconName: "x"
                                implicitWidth: 22
                                implicitHeight: 22
                                iconSize: 12
                                onClicked: App.clearCompareResults()
                            }
                        }
                        Repeater {
                            model: App.allTranslations
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    text: modelData.provider || ""
                                    color: Colors.colors.accent
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.text || ""
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    wrapMode: Text.Wrap
                                }
                            }
                        }
                    }

                    DictionaryPanel {
                        id: consoleDictionaryPanel
                        objectName: "consoleDictionaryPanel"
                        Layout.fillWidth: true
                        visible: App.dictPanelVisible || App.dictResults.length > 0
                        onCloseRequested: {
                            App.closeDictionaryPanel()
                            App.clearDictResults()
                        }
                    }

                    AnkiActions {
                        id: consoleAnkiActions
                        objectName: "consoleAnkiActions"
                        Layout.fillWidth: true
                        visible: App.lastSrc !== "" && App.lastDst !== ""
                        front: App.lastSrc
                        back: App.lastDst
                        compact: true
                        addButtonName: "consoleAnkiAddButton"
                        testButtonName: "consoleAnkiTestButton"
                        sendStatusName: "consoleAnkiSendStatus"
                        testStatusName: "consoleAnkiTestStatus"
                        contextSwitchName: "consoleAnkiContextSwitch"
                        contextModeName: "consoleAnkiContextMode"
                    }

                    // Structured footer action bar
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: Colors.colors.divider
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6

                        AppButton {
                            text: "Copy"
                            iconName: "copy"
                            variant: "secondary"
                            compact: true
                            enabled: App.lastDst !== ""
                            onClicked: App.copyText(App.lastDst)
                        }
                        Rectangle {
                            implicitWidth: 1
                            implicitHeight: 16
                            color: Colors.colors.divider
                            Layout.leftMargin: 2
                            Layout.rightMargin: 2
                        }
                        IconButton {
                            tooltip: "Speak line"
                            iconName: "play"
                            implicitWidth: 28
                            implicitHeight: 28
                            iconSize: 14
                            enabled: App.lastDst !== "" || App.lastSrc !== ""
                            onClicked: App.speakCurrent()
                        }
                        IconButton {
                            objectName: "liveEditTranslationButton"
                            tooltip: "Edit translation (saves TM override)"
                            iconName: "settings"
                            implicitWidth: 28
                            implicitHeight: 28
                            iconSize: 14
                            visible: App.lastDst !== ""
                            enabled: App.lastDst !== "" && !page.liveEditing
                            onClicked: page.beginLiveEdit()
                        }
                        IconButton {
                            tooltip: "Re-translate line"
                            iconName: "refresh-cw"
                            implicitWidth: 28
                            implicitHeight: 28
                            iconSize: 14
                            enabled: App.lastSrc !== "" && !page.activeWork
                            onClicked: App.retranslateText(App.lastSrc)
                        }
                        IconButton {
                            tooltip: "Compare all enabled providers"
                            iconName: "layers"
                            implicitWidth: 28
                            implicitHeight: 28
                            iconSize: 14
                            enabled: App.lastSrc !== "" && !page.activeWork
                            onClicked: App.compareAllProviders()
                        }
                        IconButton {
                            tooltip: "Look up selected word or source (Jisho)"
                            iconName: "search"
                            implicitWidth: 28
                            implicitHeight: 28
                            iconSize: 14
                            enabled: App.lastSrc !== ""
                            onClicked: {
                                var sel = (liveSourceField.selectedText || "").trim()
                                App.lookupWord(sel || App.lastSrc)
                            }
                        }
                        IconButton {
                            tooltip: "Add line to Anki"
                            iconName: "upload"
                            implicitWidth: 28
                            implicitHeight: 28
                            iconSize: 14
                            enabled: App.lastSrc !== "" && App.lastDst !== ""
                                     && !App.ankiSendBusy
                            onClicked: App.sendToAnki()
                        }

                        Item { Layout.fillWidth: true }

                        Text {
                            visible: App.lastProvider !== "" && App.settings.values.live_show_meta
                            text: {
                                var parts = [App.lastProvider]
                                if (App.lastLatencyMs > 0)
                                    parts.push(App.lastLatencyMs + " ms")
                                if (App.ocrEngine && App.lastLatencyMs > 0)
                                    parts.push("OCR " + Math.round(App.lastConfidence * 100) + "%")
                                return parts.join(" · ")
                            }
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontMicro
                            elide: Text.ElideRight
                            Layout.maximumWidth: 260
                        }
                    }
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
                            text: "Session log"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            font.weight: Font.DemiBold
                        }
                        Text {
                            text: App.recentHistory.count + " lines"
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontMicro
                        }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            text: "History"
                            iconName: "history"
                            variant: "ghost"
                            compact: true
                            onClicked: App.setCurrentPage(2)
                        }
                        AppButton {
                            text: "Clear"
                            variant: "ghost"
                            compact: true
                            enabled: App.contextCount > 0 || recentList.count > 0
                            ToolTip.visible: hovered
                            ToolTip.delay: 400
                            ToolTip.text: "Clears the session log and resets LLM dialogue context"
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
                            text: "Translated dialogue collects here. Your full transcript is saved in History."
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
                            Accessible.name: "Session log"
                            Accessible.description: "Use up and down arrows to select a line; Enter or Space copies it"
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
                                Accessible.description: (model.src ? "Source: " + model.src + ". " : "") + "Copy translation"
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
                                ToolTip.text: (model.src ? model.src + "\n" : "") + model.dst + "\n(Click to copy)"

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
                                        text: model.latency + " ms"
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

                Card {
                    Layout.fillWidth: true
                    padding: 14
                    cardColor: Colors.colors.mantle

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Text {
                            Layout.fillWidth: true
                            text: "Source"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            font.weight: Font.DemiBold
                        }
                        ChipLabel {
                            text: App.inputMode === "clipboard"
                                  ? (App.running ? "Clipboard watch" : "Clipboard")
                                  : ((App.inputMode === "hook" || App.hookAttached)
                                     ? (App.hookAttached ? "Hook attached" : "Hook ready")
                                     : (App.regionValid ? "Region locked" : "No region"))
                            tone: App.inputMode === "clipboard"
                                  ? (App.running ? "accent" : "muted")
                                  : ((App.inputMode === "hook" || App.hookAttached)
                                     ? (App.hookAttached ? "accent" : "muted")
                                     : (App.regionValid ? "accent" : "muted"))
                            iconName: App.inputMode === "clipboard"
                                      ? (App.running ? "check" : "copy")
                                      : ((App.inputMode === "hook" || App.hookAttached)
                                         ? (App.hookAttached ? "check" : "terminal")
                                         : (App.regionValid ? "check" : "crosshair"))
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: {
                            if (App.inputMode === "clipboard") {
                                return App.running
                                       ? "Watching clipboard for new text"
                                       : "Press Start translating to watch clipboard"
                            }
                            if (App.inputMode === "hook" || App.hookAttached) {
                                if (!App.hookAttached)
                                    return "Attach a game in Profiles → Game & Hooks"
                                var hp = [App.hookBackendActive || "Hook",
                                          App.hookStatusText === "detached" ? "Detached" : App.hookStatusText]
                                if (App.hookSelectedName) hp.push(App.hookSelectedName)
                                return hp.join(" · ")
                            }
                            if (!App.regionValid)
                                return "No capture region selected"
                            var parts = [App.regionText]
                            if (App.captureBackend) parts.push(App.captureBackend)
                            if (App.ocrEngine) parts.push(App.ocrEngine)
                            if (App.portalPinned)
                                parts.push("pinned: " + (App.portalSourceTitle || App.portalSourceType || "window"))
                            return parts.join(" · ")
                        }
                        color: Colors.colors.textMuted
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        wrapMode: Text.Wrap
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        visible: (App.hookAttached && App.hookThreadCount > 0)
                                 || (App.wayland && App.portalAvailable && !App.portalPinned && App.inputMode !== "hook" && !App.hookAttached)
                        spacing: 8

                        AppButton {
                            id: liveThreadsButton
                            visible: App.hookAttached && App.hookThreadCount > 0
                            text: "Threads (" + App.hookThreadCount + ")"
                            variant: "secondary"
                            compact: true
                            onClicked: liveThreadsPopup.open()
                        }

                        Popup {
                            id: liveThreadsPopup
                            parent: liveThreadsButton
                            x: -160
                            y: liveThreadsButton.height + 6
                            width: 340
                            padding: 8
                            modal: false
                            focus: true
                            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
                            onOpened: liveThreadsList.forceActiveFocus(Qt.TabFocusReason)

                            background: Rectangle {
                                color: Colors.colors.mantle
                                radius: Colors.metrics.radiusMd
                                border.width: 1
                                border.color: Colors.colors.border
                                Accessible.role: Accessible.Dialog
                                Accessible.name: "Hook threads"
                                Accessible.description: "Select a thread to attach; activate the circle to multi-select"
                            }

                            contentItem: ColumnLayout {
                                spacing: 6
                                Text {
                                    text: "Select hook thread (click ●/○ to multi-select)"
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    Layout.fillWidth: true
                                }
                                ListView {
                                    id: liveThreadsList
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: Math.min(240, contentHeight)
                                    clip: true
                                    focus: true
                                    activeFocusOnTab: true
                                    currentIndex: 0
                                    Accessible.role: Accessible.List
                                    Accessible.name: "Hook threads"
                                    model: App.hookThreads
                                    ScrollBar.vertical: AppScrollBar {}
                                    delegate: ItemDelegate {
                                        width: ListView.view ? ListView.view.width : 0
                                        height: 40
                                        hoverEnabled: true
                                        activeFocusOnTab: true
                                        Accessible.role: Accessible.ListItem
                                        Accessible.name: model.name + (model.selected ? ", selected" : ", not selected")
                                        Accessible.description: model.preview || ""
                                        Accessible.checkable: true
                                        Accessible.checked: !!model.selected
                                        Accessible.focusable: true
                                        onClicked: App.selectHookThread(model.threadId, false)
                                        Keys.onReturnPressed: function(event) {
                                            App.selectHookThread(model.threadId, false)
                                            event.accepted = true
                                        }
                                        Keys.onEnterPressed: function(event) {
                                            App.selectHookThread(model.threadId, false)
                                            event.accepted = true
                                        }
                                        background: Rectangle {
                                            radius: 4
                                            color: model.selected ? Colors.colors.accentFaint
                                                 : (parent.hovered ? Colors.colors.cardHover : "transparent")
                                        }
                                        contentItem: ColumnLayout {
                                            spacing: 1
                                            RowLayout {
                                                Layout.fillWidth: true
                                                spacing: 4
                                                AbstractButton {
                                                    implicitWidth: 16
                                                    implicitHeight: 16
                                                    activeFocusOnTab: true
                                                    onClicked: App.selectHookThread(model.threadId, true)
                                                    Accessible.role: Accessible.CheckBox
                                                    Accessible.name: "Multi-select thread " + model.name
                                                    Accessible.checkable: true
                                                    Accessible.checked: !!model.selected
                                                    Accessible.focusable: true
                                                    function activate() {
                                                        clicked()
                                                    }
                                                    Keys.onReturnPressed: function(event) {
                                                        activate()
                                                        event.accepted = true
                                                    }
                                                    Keys.onEnterPressed: function(event) {
                                                        activate()
                                                        event.accepted = true
                                                    }
                                                    contentItem: Text {
                                                        text: model.selected ? "●" : "○"
                                                        color: model.selected ? Colors.colors.accent : Colors.colors.textMuted
                                                        font.family: Colors.monoFamily
                                                        font.pixelSize: Colors.metrics.fontMicro
                                                        horizontalAlignment: Text.AlignHCenter
                                                        verticalAlignment: Text.AlignVCenter
                                                    }
                                                }
                                                Text {
                                                    text: model.name + "  ×" + model.count
                                                    color: model.selected ? Colors.colors.accent : Colors.colors.textPrimary
                                                    font.family: Colors.monoFamily
                                                    font.pixelSize: Colors.metrics.fontMicro
                                                    elide: Text.ElideRight
                                                    Layout.fillWidth: true
                                                }
                                            }
                                            Text {
                                                text: model.preview || ""
                                                color: Colors.colors.textSecondary
                                                font.family: Colors.fontFamily
                                                font.pixelSize: Colors.metrics.fontCaption
                                                elide: Text.ElideRight
                                                Layout.fillWidth: true
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        AppButton {
                            visible: App.wayland && App.portalAvailable && !App.portalPinned && App.inputMode !== "hook" && !App.hookAttached
                            text: "Pin window"
                            iconName: "monitor"
                            variant: "secondary"
                            compact: true
                            onClicked: App.selectPortalWindow()
                        }
                    }
                }

                // Applied provider chain (never unsaved draft values/secrets)
                Card {
                    objectName: "activeChainCard"
                    Layout.fillWidth: true
                    padding: 14
                    cardColor: Colors.colors.mantle

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Text {
                            Layout.fillWidth: true
                            text: "Active chain"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            font.weight: Font.DemiBold
                        }
                        Badge {
                            visible: App.settings.dirty
                            text: "Draft unsaved"
                            tone: "warning"
                        }
                        AppButton {
                            text: "Edit"
                            variant: "ghost"
                            compact: true
                            onClicked: {
                                App.setCurrentPage(3)
                                App.setSettingsPage(3)
                            }
                        }
                    }

                    Text {
                        visible: page.activeChain.length === 0
                        Layout.fillWidth: true
                        text: "No active providers"
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                    }

                    Repeater {
                        model: page.activeChain
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                text: modelData.position + "."
                                color: Colors.colors.textMuted
                                font.family: Colors.monoFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                Layout.alignment: Qt.AlignTop
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 0
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.name
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.type + (modelData.model ? " · " + modelData.model : "")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }

                    Text {
                        visible: App.settings.dirty
                        Layout.fillWidth: true
                        text: "Settings changed — save Settings to apply the draft chain."
                        color: Colors.colors.warning
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontMicro
                        wrapMode: Text.Wrap
                    }
                }

                // Unified quiet telemetry surface
                Rectangle {
                    objectName: "metricStrip"
                    Layout.fillWidth: true
                    visible: App.settings.values.live_show_pipeline
                    implicitHeight: telemetryCol.implicitHeight
                    radius: Colors.metrics.radiusMd
                    color: Colors.colors.mantle
                    border.width: 1
                    border.color: Colors.colors.border

                    ColumnLayout {
                        id: telemetryCol
                        anchors.fill: parent
                        spacing: 0

                        // Compact 4-stage latency row
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: 12
                            spacing: 8

                            Repeater {
                                model: [
                                    { label: "Capture", stat: page.chainStats.capture, active: page.activeWork && (App.stage === "capture" || App.stage === "settling") },
                                    { label: "OCR", stat: page.chainStats.ocr, active: page.activeWork && App.stage === "ocr" },
                                    { label: "Translate", stat: page.chainStats.translate, active: page.activeWork && App.stage === "translate" },
                                    { label: "Total", stat: page.chainStats.total, active: false, accent: true }
                                ]
                                ColumnLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        text: modelData.label
                                        color: modelData.active ? Colors.colors.accent : Colors.colors.textMuted
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontMicro
                                        font.weight: Font.Medium
                                    }
                                    Text {
                                        readonly property string displayVal: page.stageDisplay(modelData.stat)
                                        text: displayVal
                                        color: displayVal === "—" ? Colors.colors.textMuted
                                               : (modelData.accent ? Colors.colors.accent : Colors.colors.textPrimary)
                                        font.family: Colors.monoFamily
                                        font.pixelSize: Colors.metrics.fontSmall
                                        font.weight: Font.DemiBold
                                    }
                                }
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 1
                            color: Colors.colors.divider
                        }

                        // 2x2 quiet metrics grid
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2
                            columnSpacing: 0
                            rowSpacing: 0

                            MetricPanel {
                                label: "LATENCY · 60S"
                                Sparkline {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 32
                                    points: App.stats.sparkline
                                    lineColor: Colors.colors.success
                                    refLine: page.chainStats.total.p95
                                }
                                caption: page.hasReads
                                         ? ("p50 " + page.chainStats.total.p50 + " · p95 " + page.chainStats.total.p95)
                                         : "no samples yet"
                            }
                            MetricPanel {
                                label: "READABILITY"
                                value: page.hasReads ? (Math.round(App.stats.readability * 100) + "%") : "—"
                                valueColor: page.hasReads ? Colors.colors.success : Colors.colors.textMuted
                                barValue: page.hasReads ? App.stats.readability : 0
                                barColor: Colors.colors.success
                                caption: App.stats.reads + " ok · " + App.stats.dropped + " drop"
                            }
                            MetricPanel {
                                label: "OCR CONFIDENCE"
                                value: App.lastConfidence > 0 ? Math.round(App.lastConfidence * 100) + "%" : "—"
                                barValue: App.lastConfidence
                                barColor: Colors.colors.accent
                                caption: App.ocrEngine ? App.ocrEngine : "no read yet"
                            }
                            MetricPanel {
                                label: "SESSION"
                                value: {
                                    var u = App.stats.uptimeSeconds
                                    var m = Math.floor(u / 60)
                                    var s = u % 60
                                    return m + ":" + (s < 10 ? "0" : "") + s
                                }
                                caption: App.recentHistory.count + " lines · " + App.stats.errors + " err"
                            }
                        }
                    }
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
            Accessible.name: "Overlay quick controls"
            Accessible.description: "Adjust overlay font size and position; Escape closes"
        }

        contentItem: ColumnLayout {
            width: overlayQuickPopup.availableWidth
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: "Overlay quick controls"
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontTitle3
                    font.weight: Font.DemiBold
                }
                IconButton {
                    id: overlayQuickCloseButton
                    objectName: "overlayQuickControlsCloseButton"
                    iconName: "x"
                    tooltip: "Close overlay quick controls"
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
