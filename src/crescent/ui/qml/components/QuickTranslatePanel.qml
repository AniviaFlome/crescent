import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Item {
    id: root
    objectName: "quickTranslatePanel"
    anchors.fill: parent
    visible: App.quickTranslateVisible
    z: 70
    focus: visible
    Accessible.role: Accessible.Dialog
    Accessible.name: qsTr("Quick translate")
    Accessible.description: qsTr("Translate typed, pasted, clipboard, subtitle, or image text. Escape closes.")
    Accessible.focusable: true

    property Item previousFocus: null
    readonly property var quickProgress: App.quickTranslateProgress || ({})

    function submit() {
        var selected = (input.selectedText || "").trim()
        var text = selected.length > 0 ? selected : input.text
        App.quickTranslateText(text)
    }

    function clearAll() {
        input.text = ""
        App.clearQuickTranslateResult()
        input.forceActiveFocus()
    }

    onVisibleChanged: {
        if (visible) {
            previousFocus = Window.activeFocusItem
            Qt.callLater(function() {
                if (root.visible && input)
                    input.forceActiveFocus(Qt.TabFocusReason)
            })
        } else {
            var target = previousFocus
            previousFocus = null
            if (target && target.visible)
                Qt.callLater(function() { target.forceActiveFocus(Qt.OtherFocusReason) })
        }
    }

    Keys.onEscapePressed: function(event) {
        App.closeQuickTranslate()
        event.accepted = true
    }

    // Modal scrim: clicking outside the panel dismisses it.
    Rectangle {
        anchors.fill: parent
        color: Colors.colors.crust
        opacity: 0.78
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
            onClicked: App.closeQuickTranslate()
        }
    }

    DropArea {
        id: quickDropArea
        objectName: "quickTranslateDropArea"
        anchors.fill: parent
        onDropped: function(drop) {
            if (drop && drop.urls)
                App.quickTranslateDroppedUrls(drop.urls)
        }
    }

    Rectangle {
        id: dialog
        objectName: "quickTranslateDialog"
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, 660)
        height: Math.min(parent.height - 48, 580)
        Accessible.role: Accessible.Dialog
        Accessible.name: qsTr("Quick translate dialog")
        radius: Colors.metrics.radiusLg
        color: Colors.colors.mantle
        border.width: 1
        border.color: quickDropArea.containsDrag
                     ? Colors.colors.accent : Colors.colors.borderStrong

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 18
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                IconImage {
                    name: "languages"
                    size: 18
                    color: Colors.colors.accent
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1

                    Text {
                        Layout.fillWidth: true
                        text: qsTr("Quick translate")
                        color: Colors.colors.textPrimary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontTitle3
                        font.weight: Font.DemiBold
                    }
                    Text {
                        Layout.fillWidth: true
                        text: qsTr("Translate typed or pasted text, clipboard content, subtitles, or images.")
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        wrapMode: Text.Wrap
                    }
                }
                IconButton {
                    objectName: "quickTranslateCloseButton"
                    iconName: "x"
                    tooltip: qsTr("Close quick translate")
                    onClicked: App.closeQuickTranslate()
                }
            }

            AppTextArea {
                id: input
                objectName: "quickTranslateInput"
                Layout.fillWidth: true
                Layout.preferredHeight: 104
                textFormat: TextEdit.PlainText
                placeholderText: qsTr("Type or paste text (or select a passage and press Translate)…")
                Accessible.name: qsTr("Text to translate")
                Accessible.description: qsTr("Press Ctrl+Enter to translate; Escape closes the panel")
                Keys.onPressed: function(event) {
                    if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                            && (event.modifiers & Qt.ControlModifier)) {
                        root.submit()
                        event.accepted = true
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 6

                AppButton {
                    objectName: "quickTranslateSubmitButton"
                    text: qsTr("Translate")
                    iconName: "play"
                    variant: "primary"
                    compact: true
                    enabled: !App.quickTranslateBusy
                    onClicked: root.submit()
                }
                AppButton {
                    objectName: "quickTranslatePasteButton"
                    text: qsTr("Paste")
                    iconName: "copy"
                    variant: "secondary"
                    compact: true
                    onClicked: {
                        var text = App.loadQuickTranslateClipboard()
                        if (text !== "") {
                            input.text = text
                            input.forceActiveFocus()
                        }
                    }
                }
                AppButton {
                    objectName: "quickTranslateClipboardButton"
                    text: qsTr("Translate clipboard")
                    variant: "secondary"
                    compact: true
                    enabled: !App.quickTranslateBusy
                    onClicked: App.quickTranslateClipboard()
                }
                AppButton {
                    objectName: "quickTranslateFileButton"
                    text: qsTr("File…")
                    iconName: "folder-open"
                    variant: "ghost"
                    compact: true
                    enabled: !App.quickTranslateBusy
                    onClicked: App.quickTranslateFileDialog()
                }
                AppButton {
                    objectName: "quickTranslateImageButton"
                    text: qsTr("Image…")
                    iconName: "image"
                    variant: "ghost"
                    compact: true
                    enabled: !App.quickTranslateBusy
                    onClicked: App.quickTranslateImageDialog()
                }
                Item { Layout.fillWidth: true }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 34
                radius: Colors.metrics.radiusSm
                color: quickDropArea.containsDrag
                       ? Colors.colors.accentFaint : Colors.colors.surface0
                border.width: 1
                border.color: quickDropArea.containsDrag
                              ? Colors.colors.accent : Colors.colors.border

                Text {
                    anchors.centerIn: parent
                    width: parent.width - 20
                    horizontalAlignment: Text.AlignHCenter
                    elide: Text.ElideRight
                    text: qsTr("Drop a text/subtitle file (.txt .md .json .lrc .srt .vtt .ass) or image here")
                    color: quickDropArea.containsDrag
                           ? Colors.colors.accent : Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                visible: App.quickTranslateBusy
                         || App.quickTranslateTotal > 0
                         || App.quickTranslateStatus !== ""

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Text {
                        objectName: "quickTranslateStatusText"
                        Layout.fillWidth: true
                        text: App.quickTranslateStatus
                        color: Colors.colors.textSecondary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        elide: Text.ElideRight
                    }
                    Text {
                        objectName: "quickTranslateCountText"
                        visible: App.quickTranslateTotal > 0
                        text: App.quickTranslateCompleted + " / " + App.quickTranslateTotal
                        color: Colors.colors.textMuted
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontMicro
                    }
                    AppButton {
                        objectName: "quickTranslateCancelButton"
                        visible: App.quickTranslateBusy
                        text: qsTr("Cancel")
                        variant: "ghostDanger"
                        compact: true
                        onClicked: App.cancelQuickTranslate()
                    }
                }

                ProgressBar {
                    id: progressBar
                    objectName: "quickTranslateProgressBar"
                    Accessible.role: Accessible.ProgressBar
                    Accessible.name: qsTr("Translation progress")
                    Layout.fillWidth: true
                    Layout.preferredHeight: 4
                    visible: App.quickTranslateBusy
                             || App.quickTranslateTotal > 0
                    from: 0
                    to: Math.max(1, App.quickTranslateTotal)
                    value: Math.min(App.quickTranslateCompleted,
                                    Math.max(1, App.quickTranslateTotal))
                    indeterminate: App.quickTranslateBusy
                                   && App.quickTranslateTotal <= 0

                    background: Rectangle {
                        implicitHeight: 4
                        radius: 2
                        color: Colors.colors.surface1
                    }
                    contentItem: Item {
                        Rectangle {
                            height: parent.height
                            radius: 2
                            color: Colors.colors.accent
                            width: progressBar.indeterminate
                                   ? parent.width * 0.35
                                   : parent.width * progressBar.position
                        }
                    }
                }
            }

            Banner {
                objectName: "quickTranslateErrorBanner"
                Layout.fillWidth: true
                visible: App.quickTranslateError !== ""
                text: App.quickTranslateError
                tone: "danger"
                onDismissed: App.clearQuickTranslateError()
            }

            Rectangle {
                objectName: "quickTranslateResultCard"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: visible ? 110 : 0
                visible: App.quickTranslateSrc !== ""
                         || App.quickTranslateDst !== ""
                         || App.quickTranslateMessage !== ""
                radius: Colors.metrics.radiusMd
                color: Colors.colors.surface0
                border.width: 1
                border.color: Colors.colors.border

                AppScrollView {
                    id: resultScroll
                    anchors.fill: parent
                    anchors.margins: 10
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: resultScroll.availableWidth
                        spacing: 6

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                text: qsTr("Result")
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                font.weight: Font.Medium
                            }
                            Text {
                                objectName: "quickTranslateResultProvider"
                                visible: App.quickTranslateProvider !== ""
                                text: App.quickTranslateProvider
                                color: Colors.colors.accent
                                font.family: Colors.monoFamily
                                font.pixelSize: Colors.metrics.fontMicro
                            }
                            Item { Layout.fillWidth: true }
                        }

                        TextArea {
                            objectName: "quickTranslateResultSrc"
                            Layout.fillWidth: true
                            visible: App.quickTranslateSrc !== ""
                            Accessible.role: Accessible.EditableText
                            Accessible.name: qsTr("Result source text")
                            Accessible.description: qsTr("Read-only original text")
                            Accessible.focusable: true
                            activeFocusOnTab: true
                            implicitHeight: contentHeight
                            text: App.quickTranslateSrc
                            textFormat: TextEdit.PlainText
                            readOnly: true
                            selectByMouse: true
                            wrapMode: TextEdit.Wrap
                            padding: 0
                            color: Colors.colors.textSecondary
                            selectionColor: Colors.colors.accent
                            selectedTextColor: Colors.colors.onAccent
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            background: null
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 1
                            visible: App.quickTranslateSrc !== ""
                                     && App.quickTranslateDst !== ""
                            color: Colors.colors.divider
                        }
                        TextArea {
                            objectName: "quickTranslateResultDst"
                            Layout.fillWidth: true
                            visible: App.quickTranslateDst !== ""
                            Accessible.role: Accessible.EditableText
                            Accessible.name: qsTr("Translation result")
                            Accessible.description: qsTr("Read-only translated text")
                            Accessible.focusable: true
                            activeFocusOnTab: true
                            implicitHeight: contentHeight
                            text: App.quickTranslateDst
                            textFormat: TextEdit.PlainText
                            readOnly: true
                            selectByMouse: true
                            wrapMode: TextEdit.Wrap
                            padding: 0
                            color: Colors.colors.textPrimary
                            selectionColor: Colors.colors.accent
                            selectedTextColor: Colors.colors.onAccent
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBody
                            font.weight: Font.Medium
                            background: null
                        }
                        Text {
                            objectName: "quickTranslateResultMessage"
                            Layout.fillWidth: true
                            visible: App.quickTranslateMessage !== ""
                            text: App.quickTranslateMessage
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontMicro
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }

            AnkiActions {
                id: quickAnkiActions
                objectName: "quickAnkiActions"
                Layout.fillWidth: true
                visible: App.quickTranslateSrc !== "" && App.quickTranslateDst !== ""
                front: App.quickTranslateSrc
                back: App.quickTranslateDst
                compact: true
                addButtonName: "quickAnkiAddButton"
                testButtonName: "quickAnkiTestButton"
                sendStatusName: "quickAnkiSendStatus"
                testStatusName: "quickAnkiTestStatus"
                contextSwitchName: "quickAnkiContextSwitch"
                contextModeName: "quickAnkiContextMode"
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 1
                color: Colors.colors.divider
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 6

                Text {
                    Layout.fillWidth: true
                    text: qsTr("Ctrl+Enter translate · Esc close")
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    elide: Text.ElideRight
                }
                AppButton {
                    objectName: "quickTranslateClearButton"
                    text: qsTr("Clear")
                    variant: "ghost"
                    compact: true
                    enabled: input.text !== ""
                             || App.quickTranslateSrc !== ""
                             || App.quickTranslateDst !== ""
                             || App.quickTranslateError !== ""
                    onClicked: root.clearAll()
                }
                AppButton {
                    objectName: "quickTranslateCopyButton"
                    text: qsTr("Copy result")
                    iconName: "copy"
                    variant: "secondary"
                    compact: true
                    enabled: App.quickTranslateDst !== ""
                             || App.quickTranslateMessage !== ""
                    onClicked: App.copyText(App.quickTranslateDst || App.quickTranslateMessage)
                }
            }
        }
    }
}
