import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page
    objectName: "livePage"

    readonly property bool wide: page.width >= 1150
    readonly property var chainStats: App.stats.stageStats
    readonly property bool activeWork: App.busy && (App.stage === "ocr" || App.stage === "translate" || App.stage === "settling" || !App.running)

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
                    // Steady while a session runs: flipping active/ok on
                    // every poll tick made the bar flicker.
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
                    // No busy label swap: the background poll flips it every
                    // tick and the whole bar flickers. ocrOnce() already
                    // queues via _pending_once while a request is in flight.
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
                    implicitHeight: 32
                    iconSize: 16
                    onClicked: moreMenu.popup(moreButton, 0, moreButton.height)
                }

                AppMenu {
                    id: moreMenu
                    AppMenuItem {
                        text: App.inputMode === "hook" ? "Switch to OCR mode" : "Switch to Text Hook mode"
                        onTriggered: App.setInputMode(App.inputMode === "hook" ? "ocr" : "hook")
                    }
                    AppMenuItem {
                        text: App.inputMode === "clipboard" ? "Stop Clipboard Watch mode" : "Switch to Clipboard Watch mode"
                        onTriggered: App.setInputMode(App.inputMode === "clipboard" ? "ocr" : "clipboard")
                    }
                    AppMenuItem { text: "Translate clipboard"; onTriggered: App.readClipboard() }
                    AppMenuItem { text: "Translate file…"; onTriggered: App.translateFileDialog() }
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
                    AppMenuItem { text: "Add capture region…"; onTriggered: App.addExtraRegion() }
                    AppMenuItem {
                        text: "Clear extra regions (" + App.extraRegionCount + ")"
                        enabled: App.extraRegionCount > 0
                        onTriggered: App.clearExtraRegions()
                    }
                    AppMenuItem { text: "Minimize window"; onTriggered: App.minimizeWindow() }
                }

                Item { Layout.fillWidth: true }

                AppButton {
                    text: App.overlayVisible ? "Hide overlay" : "Show overlay"
                    iconName: App.overlayVisible ? "eye-off" : "eye"
                    variant: "ghost"
                    compact: true
                    onClicked: App.toggleOverlay()
                }
            }
        }

        // -- onboarding + alerts (one gutter block) ------------------------
        ColumnLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.topMargin: 12
            spacing: 12
            visible: App.onboardingVisible || App.errorText !== ""
                     || App.overlayOverlapsRegion || App.captureOverlapsApp || App.regionStale

            OnboardingCard {
                Layout.fillWidth: true
                visible: App.onboardingVisible
            }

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

        // -- dense workspace ----------------------------------------------
        AppScrollView {
            id: liveScroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: 12
            Layout.leftMargin: 16
            Layout.rightMargin: 0
            rightPadding: 16
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical: AppScrollBar {}

            GridLayout {
                width: liveScroll.availableWidth
                columns: page.wide ? 3 : 1
                columnSpacing: 12
                rowSpacing: 12

                // ============ LEFT: source monitor + telemetry ==========
                ColumnLayout {
                    objectName: "liveLeft"
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    spacing: 12

                    SectionLabel {
                        Layout.fillWidth: true
                        text: "SOURCE MONITOR"
                        ChipLabel {
                            text: App.inputMode === "clipboard"
                                  ? (App.running ? "CLIPBOARD WATCH" : "CLIPBOARD READY")
                                  : ((App.inputMode === "hook" || App.hookAttached)
                                     ? (App.hookAttached ? "HOOK ATTACHED" : "HOOK READY")
                                     : (App.regionValid ? "REGION LOCKED" : "NO REGION"))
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

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8

                        Text {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: {
                                if (App.inputMode === "clipboard") {
                                    return App.running
                                           ? "Watching clipboard continuously for new text (self-copies ignored)"
                                           : "Clipboard Watch mode — press Start translating to watch clipboard"
                                }
                                if (App.inputMode === "hook" || App.hookAttached) {
                                    if (!App.hookAttached)
                                        return "Hook mode active — attach a game in Profiles → Game & hooks or launch with --launch-hook"
                                    var hp = [App.hookBackendActive || "Hook",
                                              App.hookStatusText === "detached" ? "Detached" : App.hookStatusText]
                                    if (App.hookSelectedName) hp.push("thread: " + App.hookSelectedName)
                                    if (App.hookThreadCount > 0) hp.push(App.hookThreadCount + " threads")
                                    return hp.join("  ·  ")
                                }
                                if (!App.regionValid)
                                    return "No capture region selected"
                                var parts = [App.regionText]
                                if (App.captureBackend) parts.push(App.captureBackend)
                                if (App.ocrEngine) parts.push("OCR " + App.ocrEngine)
                                if (App.lastConfidence > 0)
                                    parts.push("conf " + Math.round(App.lastConfidence * 100) + "%")
                                if (App.portalPinned)
                                    parts.push("pinned: " + (App.portalSourceTitle || App.portalSourceType || "window"))
                                return parts.join("  ·  ")
                            }
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontChip
                            renderType: Text.NativeRendering
                            elide: Text.ElideMiddle
                        }

                        AppButton {
                            id: liveThreadsButton
                            visible: App.hookAttached && App.hookThreadCount > 0
                            text: "Threads (" + App.hookThreadCount + ")"
                            variant: "ghost"
                            implicitHeight: 28
                            leftPadding: 8
                            rightPadding: 8
                            onClicked: liveThreadsPopup.open()
                        }

                        Popup {
                            id: liveThreadsPopup
                            parent: liveThreadsButton
                            x: -220
                            y: liveThreadsButton.height + 6
                            width: 360
                            padding: 8
                            modal: false
                            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

                            background: Rectangle {
                                color: Colors.colors.mantle
                                radius: Colors.metrics.radiusMd
                                border.width: 1
                                border.color: Colors.colors.border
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
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: Math.min(240, contentHeight)
                                    clip: true
                                    model: App.hookThreads
                                    ScrollBar.vertical: AppScrollBar {}
                                    delegate: ItemDelegate {
                                        width: ListView.view ? ListView.view.width : 0
                                        height: 40
                                        hoverEnabled: true
                                        onClicked: App.selectHookThread(model.threadId, false)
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
                                                    onClicked: App.selectHookThread(model.threadId, true)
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
                            variant: "ghost"
                            implicitHeight: 28
                            leftPadding: 8
                            rightPadding: 8
                            iconSize: 14
                            onClicked: App.selectPortalWindow()
                        }
                    }

                    // Band rule: separates the monitor band from telemetry.
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: Colors.colors.border
                        opacity: 0.7
                    }

                    SectionLabel {
                        Layout.fillWidth: true
                        visible: App.settings.values.live_show_pipeline
                        text: "SIGNAL CHAIN"
                        Text {
                            text: "p50 · rolling 60 s"
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontMicro
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                        }
                    }

                    GridLayout {
                        Layout.fillWidth: true
                        visible: App.settings.values.live_show_pipeline
                        columns: 4
                        columnSpacing: 12
                        rowSpacing: 12

                        SignalChainCard {
                            Layout.fillWidth: true
                            stage: "CAPTURE"
                            value: page.chainStats.capture.last
                            note: "p50 " + page.chainStats.capture.p50 + " · max " + page.chainStats.capture.max
                            active: page.activeWork && (App.stage === "capture" || App.stage === "settling")
                        }
                        SignalChainCard {
                            Layout.fillWidth: true
                            stage: "OCR"
                            value: page.chainStats.ocr.last
                            note: "p50 " + page.chainStats.ocr.p50 + " · max " + page.chainStats.ocr.max
                            active: page.activeWork && App.stage === "ocr"
                        }
                        SignalChainCard {
                            Layout.fillWidth: true
                            stage: "TRANSLATE"
                            value: page.chainStats.translate.last
                            note: "p50 " + page.chainStats.translate.p50 + " · max " + page.chainStats.translate.max
                            active: page.activeWork && App.stage === "translate"
                        }
                        SignalChainCard {
                            Layout.fillWidth: true
                            stage: "OVERLAY"
                            hasValue: false
                            note: "vsync gated"
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        visible: App.settings.values.live_show_pipeline
                        spacing: 8

                        Text {
                            text: "TOTAL"
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontMicro
                            font.weight: Font.Bold
                            font.letterSpacing: 0.8
                            renderType: Text.NativeRendering
                        }
                        Text {
                            text: page.chainStats.total.last + " ms"
                            color: Colors.colors.accent
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontBodyLarge
                            font.weight: Font.Bold
                        }
                    }

                    // Band rule: separates the chain band from metrics.
                    Rectangle {
                        Layout.fillWidth: true
                        visible: App.settings.values.live_show_pipeline
                        implicitHeight: 1
                        color: Colors.colors.border
                        opacity: 0.7
                    }

                    // One bordered metric strip with hairline dividers — the
                    // reference reads this as a single instrument, not cards.
                    Rectangle {
                        objectName: "metricStrip"
                        Layout.fillWidth: true
                        implicitHeight: metricRow.implicitHeight
                        radius: Colors.metrics.radiusMd
                        color: Colors.colors.cardBg
                        border.width: 1
                        border.color: Colors.colors.border

                        RowLayout {
                            id: metricRow
                            anchors.fill: parent
                            spacing: 0

                            MetricPanel {
                                label: "LATENCY · LAST 60 S"
                                Sparkline {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 40
                                    points: App.stats.sparkline
                                    lineColor: Colors.colors.success
                                    refLine: page.chainStats.total.p95
                                }
                                caption: "p50 " + page.chainStats.total.p50
                                         + " · p95 " + page.chainStats.total.p95
                            }
                            Rectangle {
                                Layout.fillHeight: true
                                Layout.preferredWidth: 1
                                color: Colors.colors.border
                            }
                            MetricPanel {
                                label: "READABILITY"
                                value: Math.round(App.stats.readability * 100) + "%"
                                valueColor: Colors.colors.success
                                barValue: App.stats.readability
                                barColor: Colors.colors.success
                                caption: App.stats.reads + " ok · " + App.stats.dropped + " drop"
                            }
                            Rectangle {
                                Layout.fillHeight: true
                                Layout.preferredWidth: 1
                                color: Colors.colors.border
                            }
                            MetricPanel {
                                label: "OCR CONFIDENCE"
                                value: App.lastConfidence > 0 ? App.lastConfidence.toFixed(2) : "—"
                                barValue: App.lastConfidence
                                barColor: Colors.colors.accent
                                caption: App.ocrEngine ? ("engine " + App.ocrEngine) : "no read yet"
                            }
                            Rectangle {
                                Layout.fillHeight: true
                                Layout.preferredWidth: 1
                                color: Colors.colors.border
                            }
                            MetricPanel {
                                label: "SESSION"
                                value: {
                                    var u = App.stats.uptimeSeconds
                                    var m = Math.floor(u / 60)
                                    var s = u % 60
                                    return m + ":" + (s < 10 ? "0" : "") + s
                                }
                                caption: App.recentHistory.count + " lines · " + App.stats.errors + " errors"
                            }
                        }
                    }
                }

                // ============ RIGHT: live monitor + session log ==========
                // Full-height hairline separating the telemetry column.
                Rectangle {
                    Layout.fillHeight: true
                    Layout.preferredWidth: 1
                    visible: page.wide
                    color: Colors.colors.border
                }

                ColumnLayout {
                    objectName: "liveRight"
                    Layout.fillWidth: true
                    Layout.preferredWidth: page.wide ? 520 : 0
                    Layout.maximumWidth: page.wide ? 520 : Infinity
                    Layout.alignment: Qt.AlignTop
                    spacing: 12

                    SectionLabel {
                        Layout.fillWidth: true
                        text: "LIVE MONITOR"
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
                                      ? "WORKING · " + App.stage.toUpperCase()
                                      : "LIVE TRANSLATION"
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                font.letterSpacing: 1.2
                                font.weight: Font.DemiBold
                            }
                            IconButton {
                                tooltip: "Speak line"
                                iconName: "play"
                                enabled: App.lastDst !== "" || App.lastSrc !== ""
                                onClicked: App.speakCurrent()
                            }
                            IconButton {
                                tooltip: "Re-translate line"
                                iconName: "refresh-cw"
                                enabled: App.lastSrc !== "" && !page.activeWork
                                onClicked: App.retranslateText(App.lastSrc)
                            }
                            IconButton {
                                tooltip: "Compare all enabled providers"
                                iconName: "layers"
                                enabled: App.lastSrc !== "" && !page.activeWork
                                onClicked: App.compareAllProviders()
                            }
                            IconButton {
                                tooltip: "Look up selected word or source (Jisho)"
                                iconName: "search"
                                enabled: App.lastSrc !== ""
                                onClicked: {
                                    var sel = (liveSourceField.selectedText || "").trim()
                                    App.lookupWord(sel || App.lastSrc)
                                }
                            }
                            IconButton {
                                tooltip: "Send line to Anki"
                                iconName: "upload"
                                enabled: App.lastSrc !== "" && App.lastDst !== ""
                                onClicked: App.sendToAnki()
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
                            Layout.topMargin: 14
                            Layout.bottomMargin: 14
                            visible: (!App.lastSrc || !App.settings.values.live_show_source) && !App.lastDst
                            spacing: 8
                            IconImage {
                                name: "languages"
                                size: 28
                                color: Colors.colors.accent
                            }
                            Text {
                                Layout.fillWidth: true
                                text: App.regionValid ? "Ready when you are" : "Your next adventure, translated."
                                color: Colors.colors.textPrimary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontBodyLarge
                                font.weight: Font.DemiBold
                                wrapMode: Text.Wrap
                            }
                            Text {
                                Layout.fillWidth: true
                                readonly property string captureHint: App.shortcuts.capture || "Capture once"
                                text: App.regionValid
                                      ? ("Capture a line with " + captureHint + ", or start translating automatically as dialogue changes.")
                                      : "Pick the dialogue region on your screen, then capture a line."
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                wrapMode: Text.Wrap
                            }
                        }

                        Text {
                            visible: App.lastSrc !== "" && App.settings.values.live_show_source
                            text: "SOURCE" + (App.lastSrcLang ? " · " + App.lastSrcLang.toUpperCase() : "")
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontMicro
                            font.letterSpacing: 1
                        }
                        TextArea {
                            id: liveSourceField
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
                            text: {
                                var parts = [App.lastProvider]
                                if (App.lastLatencyMs > 0)
                                    parts.push(App.lastLatencyMs + " ms")
                                if (App.ocrEngine && App.lastLatencyMs > 0)
                                    parts.push("OCR " + Math.round(App.lastConfidence * 100) + "%")
                                return parts.join("  ·  ")
                            }
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontChip
                            wrapMode: Text.Wrap
                        }

                        // Simultaneous multi-provider comparison results
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: App.allTranslations.length > 0
                            spacing: 6

                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 1
                                color: Colors.colors.border
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    Layout.fillWidth: true
                                    text: "COMPARE PROVIDERS"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    font.letterSpacing: 1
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

                        // Jisho dictionary lookup results
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: App.dictResults.length > 0
                            spacing: 6

                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 1
                                color: Colors.colors.border
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    Layout.fillWidth: true
                                    text: "DICTIONARY" + (App.dictQuery ? " · " + App.dictQuery : "")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    font.letterSpacing: 1
                                    elide: Text.ElideRight
                                }
                                IconButton {
                                    tooltip: "Hide dictionary"
                                    iconName: "x"
                                    implicitWidth: 22
                                    implicitHeight: 22
                                    iconSize: 12
                                    onClicked: App.clearDictResults()
                                }
                            }
                            Repeater {
                                model: App.dictResults
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        Layout.fillWidth: true
                                        text: (modelData.word || "")
                                              + (modelData.reading && modelData.reading !== modelData.word
                                                 ? "  (" + modelData.reading + ")" : "")
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontSmall
                                        font.weight: Font.DemiBold
                                        wrapMode: Text.Wrap
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: (modelData.meanings || []).join(" · ")
                                        color: Colors.colors.textSecondary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                        wrapMode: Text.Wrap
                                    }
                                }
                            }
                        }
                    }

                    // Band rule: separates the live line from the log.
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: Colors.colors.border
                        opacity: 0.7
                    }

                    SectionLabel {
                        Layout.fillWidth: true
                        text: "SESSION LOG"
                        Text {
                            text: App.recentHistory.count + " lines"
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontMicro
                            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        visible: recentList.count === 0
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
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.min(340, contentHeight)
                        visible: count > 0
                        clip: true
                        spacing: 0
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
                            implicitHeight: 26
                            topPadding: 0
                            bottomPadding: 0
                            leftPadding: 8
                            rightPadding: 12
                            onClicked: App.copyText(model.dst)
                            ToolTip.visible: hovered
                            ToolTip.delay: 350
                            ToolTip.text: (model.src ? model.src + "\n" : "") + model.dst + "\n(Click to copy)"

                            contentItem: RowLayout {
                                spacing: 8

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
                                    color: model.latency > 2000 ? Colors.colors.warning : Colors.colors.success
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    renderType: Text.NativeRendering
                                    Layout.alignment: Qt.AlignVCenter
                                }
                            }

                            background: Rectangle {
                                color: parent.hovered ? Colors.colors.cardHover : "transparent"
                                Behavior on color {
                                    ColorAnimation { duration: 120; easing.type: Easing.OutCubic }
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
                            text: "Clear session"
                            variant: "ghost"
                            enabled: App.contextCount > 0 || recentList.count > 0
                            ToolTip.visible: hovered
                            ToolTip.delay: 400
                            ToolTip.text: "Clears the session log and resets LLM dialogue context"
                            onClicked: App.clearContext()
                        }
                    }
                }
            }
        }
    }
}
