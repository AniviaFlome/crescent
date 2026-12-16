import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import ".."

Card {
    id: root
    objectName: "translationCard"
    property bool activeWork: false
    property bool liveEditing: false
    property string liveEditError: ""

    Layout.fillWidth: true
    padding: 16
    cardColor: Colors.colors.mantle

    function beginLiveEdit() {
        if (App.lastDst === "")
            return
        liveTranslationEdit.text = String(App.lastDst || "")
        root.liveEditError = ""
        root.liveEditing = true
        liveTranslationEdit.forceActiveFocus()
    }

    function cancelLiveEdit() {
        root.liveEditError = ""
        root.liveEditing = false
    }

    function saveLiveEdit() {
        var clean = String(liveTranslationEdit.text || "").trim()
        if (clean === "") {
            root.liveEditError = qsTranslate("ConsolePage", "Translation cannot be empty")
            return
        }
        if (!App.editLastTranslation(clean)) {
            root.liveEditError = App.translationOverrideError || "Could not save translation override"
            return
        }
        root.liveEditError = ""
        root.liveEditing = false
    }

    Connections {
        target: App
        function onTranslationReady() {
            if (root.liveEditing)
                root.cancelLiveEdit()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        StatusDot {
            state: root.activeWork ? "active"
                   : (App.running || App.lastDst ? "ok" : "idle")
        }
        Text {
            Layout.fillWidth: true
            text: root.activeWork
                  ? qsTranslate("ConsolePage", "Working · ") + App.stage
                  : qsTranslate("ConsolePage", "Live translation")
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            font.weight: Font.Medium
        }
        ChipLabel {
            visible: App.running
            text: App.ocrAutoMode === "trigger"
                  ? (qsTranslate("ConsolePage", "Manual · ") + (App.shortcuts.trigger || App.shortcuts.capture || qsTranslate("ConsolePage", "F8")))
                  : (App.ocrAutoMode === "period" ? qsTranslate("ConsolePage", "Auto · Periodic") : qsTranslate("ConsolePage", "Auto · Analysis"))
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
            text: App.regionValid ? qsTranslate("ConsolePage", "Ready when you are") : qsTranslate("ConsolePage", "Your next adventure, translated.")
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontTitle3
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }
        Text {
            Layout.fillWidth: true
            readonly property string captureHint: App.shortcuts.capture || qsTranslate("ConsolePage", "Capture once")
            text: App.regionValid
                  ? (qsTranslate("ConsolePage", "Press ") + captureHint + qsTranslate("ConsolePage", " to capture a line, or start translating automatically."))
                  : qsTranslate("ConsolePage", "Pick the dialogue region on your screen, then capture a line.")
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
                text: qsTranslate("ConsolePage", "Source") + (App.lastSrcLang ? " · " + App.lastSrcLang.toUpperCase() : "")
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
                                                || root.liveEditing)
                spacing: 6
                ChipLabel {
                    visible: App.lastProvider === "memory"
                    objectName: "liveOverrideBadge"
                    text: qsTranslate("ConsolePage", "TM override")
                    tone: "accent"
                }
                Text {
                    Layout.fillWidth: true
                    visible: root.liveEditing
                    text: qsTranslate("ConsolePage", "Editing current translation")
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontMicro
                }
            }
            TextArea {
                objectName: "liveTranslationText"
                Layout.fillWidth: true
                implicitHeight: contentHeight
                visible: App.lastDst !== "" && !root.liveEditing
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
                visible: App.lastDst !== "" && root.liveEditing
                spacing: 6

                AppTextArea {
                    id: liveTranslationEdit
                    objectName: "liveTranslationEdit"
                    Layout.fillWidth: true
                    Layout.preferredHeight: 92
                    textFormat: TextEdit.PlainText
                    placeholderText: qsTranslate("ConsolePage", "Edit translation…")
                    Accessible.name: qsTranslate("ConsolePage", "Edit current translation")
                    onTextChanged: {
                        if (root.liveEditError !== "")
                            root.liveEditError = ""
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    AppButton {
                        objectName: "liveSaveOverrideButton"
                        text: qsTranslate("ConsolePage", "Save override")
                        iconName: "check"
                        variant: "primary"
                        compact: true
                        onClicked: root.saveLiveEdit()
                    }
                    AppButton {
                        objectName: "liveCancelOverrideButton"
                        text: qsTranslate("ConsolePage", "Cancel")
                        variant: "ghost"
                        compact: true
                        onClicked: root.cancelLiveEdit()
                    }
                    Text {
                        Layout.fillWidth: true
                        text: qsTranslate("ConsolePage", "Saves a translation memory override for this source line.")
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontMicro
                        wrapMode: Text.Wrap
                    }
                }
                Text {
                    objectName: "liveEditError"
                    Layout.fillWidth: true
                    visible: root.liveEditError !== ""
                    text: root.liveEditError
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
                text: qsTranslate("ConsolePage", "Compare providers")
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                font.weight: Font.Medium
            }
            IconButton {
                tooltip: qsTranslate("ConsolePage", "Hide comparison")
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
            text: qsTranslate("ConsolePage", "Copy")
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
            tooltip: qsTranslate("ConsolePage", "Speak line")
            iconName: "play"
            implicitWidth: 28
            implicitHeight: 28
            iconSize: 14
            enabled: App.lastDst !== "" || App.lastSrc !== ""
            onClicked: App.speakCurrent()
        }
        IconButton {
            objectName: "liveEditTranslationButton"
            tooltip: qsTranslate("ConsolePage", "Edit translation and save TM override")
            iconName: "settings"
            implicitWidth: 28
            implicitHeight: 28
            iconSize: 14
            visible: App.lastDst !== ""
            enabled: App.lastDst !== "" && !root.liveEditing
            onClicked: root.beginLiveEdit()
        }
        IconButton {
            tooltip: qsTranslate("ConsolePage", "Re-translate line")
            iconName: "refresh-cw"
            implicitWidth: 28
            implicitHeight: 28
            iconSize: 14
            enabled: App.lastSrc !== "" && !root.activeWork
            onClicked: App.retranslateText(App.lastSrc)
        }
        IconButton {
            tooltip: qsTranslate("ConsolePage", "Compare all enabled providers")
            iconName: "layers"
            implicitWidth: 28
            implicitHeight: 28
            iconSize: 14
            enabled: App.lastSrc !== "" && !root.activeWork
            onClicked: App.compareAllProviders()
        }
        IconButton {
            tooltip: qsTranslate("ConsolePage", "Look up selected word or source in Jisho")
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
            tooltip: qsTranslate("ConsolePage", "Add line to Anki")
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
