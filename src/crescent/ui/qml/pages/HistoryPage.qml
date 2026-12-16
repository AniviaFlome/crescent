import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/history"

Item {
    id: page

    property int selectionRevision: 0
    property real selectedTimestamp: -1
    property string selectedSrc: ""
    property bool editingTranslation: false
    property string editError: ""
    readonly property var selected: {
        // Proxy rows can change without either the count or current index changing.
        var revision = page.selectionRevision
        var count = historyList.count
        var sourceCount = App.historyModel.count
        return App.historyFilter.entryAt(historyList.currentIndex)
    }
    readonly property bool hasSelection: selected.src !== undefined
    readonly property bool filterActive: (App.historyFilter.searchText || "") !== ""
        || App.historyFilter.providerFilter !== "all"
        || App.historyFilter.sessionOnly
    Accessible.name: qsTr("History")
    Keys.onEscapePressed: function(event) {
        if (page.editingTranslation) {
            page.cancelEdit()
            event.accepted = true
        } else if (historyFilterBar.clearSearchIfFocused()) {
            event.accepted = true
        }
    }

    function activateCurrent() {
        if (historyList.currentIndex < 0)
            return
        page.rememberSelection()
    }

    function rememberSelection() {
        var e = App.historyFilter.entryAt(historyList.currentIndex)
        var nextTimestamp = e && e.src !== undefined ? Number(e.timestamp || 0) : -1
        var nextSrc = e && e.src !== undefined ? String(e.src) : ""
        if (nextTimestamp !== page.selectedTimestamp || nextSrc !== page.selectedSrc)
            page.cancelEdit()
        if (e && e.src !== undefined) {
            page.selectedTimestamp = nextTimestamp
            page.selectedSrc = nextSrc
        } else {
            page.selectedTimestamp = -1
            page.selectedSrc = ""
        }
    }

    function beginEdit() {
        if (!page.hasSelection || page.selected.sourceRow === undefined)
            return
        historyTranslationEdit.text = String(page.selected.dst || "")
        page.editError = ""
        page.editingTranslation = true
        historyTranslationEdit.forceActiveFocus()
    }

    function cancelEdit() {
        if (page.editingTranslation || page.editError !== "")
            page.editError = ""
        page.editingTranslation = false
    }

    function saveEdit() {
        if (!page.hasSelection || page.selected.sourceRow === undefined) {
            page.editError = qsTr("Select a history line to edit")
            return
        }
        var clean = String(historyTranslationEdit.text || "").trim()
        if (clean === "") {
            page.editError = qsTr("Translation cannot be empty")
            return
        }
        if (!App.editHistoryTranslation(page.selected.sourceRow, clean)) {
            page.editError = App.translationOverrideError || qsTr("Could not save translation override")
            return
        }
        page.editingTranslation = false
        page.editError = ""
    }

    Connections {
        target: App.historyFilter
        function onChanged() {
            if (historyList.count === 0) {
                historyList.currentIndex = -1
            } else if (historyFilterBar.followNewest) {
                historyList.currentIndex = 0
                historyList.positionViewAtBeginning()
                page.rememberSelection()
            } else {
                var kept = page.selectedTimestamp >= 0
                    ? App.historyFilter.findEntry(page.selectedTimestamp, page.selectedSrc)
                    : -1
                if (kept >= 0) {
                    historyList.currentIndex = kept
                } else {
                    historyList.currentIndex = Math.max(0, Math.min(historyList.currentIndex, historyList.count - 1))
                    page.rememberSelection()
                }
            }
            page.selectionRevision++
        }
    }
    Connections {
        target: App.historyModel
        function onChanged() { page.selectionRevision++ }
    }

    Shortcut {
        sequences: [StandardKey.Find]
        enabled: App.currentPage === 2 && !App.hotkeyCaptureActive
        onActivated: historyFilterBar.focusSearch()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing16
        spacing: Colors.metrics.spacing16

        HistoryHeader {
            filterActive: page.filterActive
            filteredCount: historyList.count
            onClearRequested: clearDialog.open()
        }

        HistoryFilterBar {
            id: historyFilterBar
            filterActive: page.filterActive
            filteredCount: historyList.count
            totalCount: App.historyModel.count
            onFollowNewestActivated: {
                if (historyList.count > 0) {
                    historyList.currentIndex = 0
                    historyList.positionViewAtBeginning()
                    page.rememberSelection()
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.minimumWidth: 240
                Layout.preferredWidth: Math.max(240, Math.min(340, page.width * 0.4))
                Layout.fillHeight: true
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 1
                border.color: Colors.colors.border

                ListView {
                    id: historyList
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    spacing: 0
                    focus: true
                    activeFocusOnTab: true
                    keyNavigationEnabled: true
                    Accessible.role: Accessible.List
                    Accessible.name: qsTr("History transcript")
                    Accessible.description: qsTr("Use up and down arrows to select a line; Enter or Space activates the selected line")
                    model: App.historyFilter
                    ScrollBar.vertical: AppScrollBar {}
                    Keys.onReturnPressed: function(event) {
                        page.activateCurrent()
                        event.accepted = true
                    }
                    Keys.onEnterPressed: function(event) {
                        page.activateCurrent()
                        event.accepted = true
                    }
                    Keys.onSpacePressed: function(event) {
                        page.activateCurrent()
                        event.accepted = true
                    }
                    Keys.onUpPressed: {
                        if (currentIndex > 0) {
                            currentIndex--
                            page.rememberSelection()
                        }
                    }
                    Keys.onDownPressed: {
                        if (currentIndex < count - 1) {
                            currentIndex++
                            page.rememberSelection()
                        }
                    }
                    Keys.onDeletePressed: {
                        if (currentIndex >= 0)
                            App.historyFilter.removeAt(currentIndex)
                    }
                    delegate: HistoryDelegate {
                        onClicked: {
                            historyList.currentIndex = index
                            page.rememberSelection()
                        }
                    }
                    onCountChanged: {
                        if (count === 0)
                            currentIndex = -1
                        else if (historyFilterBar.followNewest) {
                            currentIndex = 0
                            positionViewAtBeginning()
                            page.rememberSelection()
                        }
                    }
                }
                HistoryEmptyState {
                    anchors.centerIn: parent
                    width: Math.max(0, parent.width - 24)
                    visible: historyList.count === 0
                }
            }

            AppScrollView {
                id: detailScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                clip: true
                rightPadding: Colors.metrics.spacing12
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ScrollBar.vertical: AppScrollBar {}

                ColumnLayout {
                    width: detailScroll.availableWidth
                    spacing: Colors.metrics.spacing16

                    HistoryDictionaryCard {}

                    Card {
                        Layout.fillWidth: true
                        title: qsTr("Line")
                        subtitle: page.hasSelection
                            ? page.selected.time + " · " + page.selected.provider + " · " + (page.selected.engine || qsTr("ocr"))
                              + (page.selected.latency > 0 ? " · " + page.selected.latency + qsTr(" ms") : "")
                            : qsTr("Select a line from the transcript")
                        HistorySourceText {
                            id: historySourceArea
                            visible: page.hasSelection
                            text: page.selected.src || ""
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 1
                            visible: page.hasSelection
                            color: Colors.colors.divider
                        }
                        HistoryEditedBadge {
                            visible: page.hasSelection && !!page.selected.edited
                        }
                        HistoryTranslationText {
                            visible: page.hasSelection && !page.editingTranslation
                            text: page.selected.dst || ""
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: page.hasSelection && page.editingTranslation
                            spacing: 6

                            AppTextArea {
                                id: historyTranslationEdit
                                objectName: "historyTranslationEdit"
                                Layout.fillWidth: true
                                Layout.preferredHeight: 96
                                textFormat: TextEdit.PlainText
                                placeholderText: qsTr("Edit translation…")
                                Accessible.name: qsTr("Edit translation")
                                Accessible.description: qsTr("Edit the translation for this line; Escape cancels")
                                onTextChanged: {
                                    if (page.editError !== "")
                                        page.editError = ""
                                }
                            }
                            HistoryEditActions {
                                onSaveRequested: page.saveEdit()
                                onCancelRequested: page.cancelEdit()
                            }
                            Text {
                                objectName: "historyEditError"
                                Layout.fillWidth: true
                                visible: page.editError !== ""
                                text: page.editError
                                color: Colors.colors.warning
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                wrapMode: Text.Wrap
                            }
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 1
                            visible: page.hasSelection
                            color: Colors.colors.divider
                        }
                        HistoryLineActions {
                            hasSelection: page.hasSelection
                            editingTranslation: page.editingTranslation
                            sourceText: page.selected.src || ""
                            translatedText: page.selected.dst || ""
                            onEditRequested: page.beginEdit()
                        }
                        HistoryLineLookupActions {
                            hasSelection: page.hasSelection
                            canDelete: historyList.currentIndex >= 0
                            onLookupRequested: {
                                var sel = (historySourceArea.selectedText || "").trim()
                                App.lookupWord(sel || page.selected.src)
                            }
                            onDeleteRequested: App.historyFilter.removeAt(historyList.currentIndex)
                        }
                        AnkiActions {
                            id: historyAnkiActions
                            objectName: "historyAnkiActions"
                            Layout.fillWidth: true
                            visible: page.hasSelection
                            front: page.selected.src || ""
                            back: page.selected.dst || ""
                            addButtonName: "historyAnkiAddButton"
                            testButtonName: "historyAnkiTestButton"
                            sendStatusName: "historyAnkiSendStatus"
                            testStatusName: "historyAnkiTestStatus"
                            contextSwitchName: "historyAnkiContextSwitch"
                            contextModeName: "historyAnkiContextMode"
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: clearDialog
        title: qsTr("Clear all history?")
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(420, page.width - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        implicitHeight: 240
        onOpened: {
            var cancelButton = clearDialog.standardButton(Dialog.Cancel)
            if (cancelButton)
                cancelButton.forceActiveFocus(Qt.OtherFocusReason)
        }
        contentItem: Text {
            id: clearMessage
            width: clearDialog.availableWidth
            Accessible.role: Accessible.StaticText
            Accessible.name: text
            text: qsTr("Delete all ") + App.historyModel.count + qsTr(" transcript lines, including lines hidden by filters? This cannot be undone. Export first if you need a copy.")
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontBody
            wrapMode: Text.Wrap
        }
        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.border
            Accessible.role: Accessible.Dialog
            Accessible.name: qsTr("Clear all history?")
            Accessible.description: qsTr("Confirms clearing all transcript history; Escape cancels")
        }
        onAccepted: App.clearHistory()
    }
}
