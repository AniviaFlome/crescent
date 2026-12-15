import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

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
        } else if (historySearchField.activeFocus && historySearchField.text !== "") {
            App.historyFilter.setSearchText("")
            historySearchField.text = ""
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
            } else if (followNewest.checked) {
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
        onActivated: {
            historySearchField.forceActiveFocus()
            historySearchField.selectAll()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing16
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: qsTr("History")
            subtitle: qsTr("Search the transcript or select a line to copy it.")
            AppButton {
                text: qsTr("Config folder")
                iconName: "folder-open"
                variant: "ghost"
                onClicked: App.openConfigFolder()
            }
            AppButton {
                visible: page.filterActive
                text: qsTr("Export filtered")
                iconName: "download"
                variant: "ghost"
                enabled: historyList.count > 0
                onClicked: App.exportFilteredHistoryDialog()
            }
            AppButton {
                text: qsTr("Export all")
                iconName: "download"
                variant: "secondary"
                enabled: App.historyModel.count > 0
                onClicked: App.exportHistoryDialog()
            }
            AppButton {
                text: qsTr("Clear all")
                iconName: "trash-2"
                variant: "ghostDanger"
                enabled: App.historyModel.count > 0
                onClicked: clearDialog.open()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.rightMargin: Colors.metrics.spacing12
            spacing: Colors.metrics.spacing8
            AppTextField {
                id: historySearchField
                Layout.fillWidth: true
                Layout.minimumWidth: 160
                Layout.maximumWidth: 360
                rightPadding: historySearchField.text.length > 0 ? 32 : 12
                placeholderText: qsTr("Search source or translation… (Ctrl+F)")
                text: App.historyFilter.searchText
                onTextEdited: App.historyFilter.setSearchText(text)
                Accessible.name: qsTr("Search history")
                Accessible.description: qsTr("Filter history by source or translation; Escape clears")
                Keys.onEscapePressed: function(event) {
                    if (text !== "") {
                        App.historyFilter.setSearchText("")
                        text = ""
                        event.accepted = true
                    }
                }
                Connections {
                    target: App.historyFilter
                    function onChanged() {
                        if (!historySearchField.activeFocus && historySearchField.text !== App.historyFilter.searchText)
                            historySearchField.text = App.historyFilter.searchText
                    }
                }
                IconButton {
                    visible: historySearchField.text.length > 0
                    iconName: "x"
                    iconSize: 13
                    implicitWidth: 24
                    implicitHeight: 24
                    tooltip: qsTr("Clear search")
                    anchors.right: parent.right
                    anchors.rightMargin: 4
                    anchors.verticalCenter: parent.verticalCenter
                    onClicked: {
                        App.historyFilter.setSearchText("")
                        historySearchField.text = ""
                        historySearchField.forceActiveFocus()
                    }
                }
            }
            AppComboBox {
                id: providerFilterCombo
                Layout.preferredWidth: 160
                model: {
                    var names = ["all"]
                    var sources = [App.providerNames, App.historyModel.providerNames]
                    for (var s = 0; s < sources.length; s++) {
                        var arr = sources[s] || []
                        for (var i = 0; i < arr.length; i++) {
                            if (names.indexOf(arr[i]) < 0)
                                names.push(arr[i])
                        }
                    }
                    var active = App.historyFilter.providerFilter
                    if (active && names.indexOf(active) < 0)
                        names.push(active)
                    return names
                }
                function syncIndex() {
                    currentIndex = Math.max(0, model.indexOf(App.historyFilter.providerFilter))
                }
                Component.onCompleted: syncIndex()
                onModelChanged: syncIndex()
                Connections {
                    target: App.historyFilter
                    function onChanged() { providerFilterCombo.syncIndex() }
                }
                displayFor: function(name) {
                    return name === "all" ? qsTr("All providers") : Labels.option(name)
                }
                Accessible.name: qsTr("Filter by provider")
                onActivated: App.historyFilter.setProviderFilter(model[currentIndex])
            }
            AppSwitch {
                id: sessionOnlySwitch
                Layout.alignment: Qt.AlignVCenter
                text: qsTr("This session")
                checked: App.historyFilter.sessionOnly
                onToggled: App.historyFilter.setSessionOnly(checked)
                Connections {
                    target: App.historyFilter
                    function onChanged() { sessionOnlySwitch.checked = App.historyFilter.sessionOnly }
                }
            }
            AppSwitch {
                id: followNewest
                Layout.alignment: Qt.AlignVCenter
                text: qsTr("Follow newest")
                checked: true
                onToggled: {
                    if (checked && historyList.count > 0) {
                        historyList.currentIndex = 0
                        historyList.positionViewAtBeginning()
                        page.rememberSelection()
                    }
                }
            }
            Item { Layout.fillWidth: true }
            Badge {
                text: historyList.count + " / " + App.historyModel.count
                tone: page.filterActive ? "accent" : "muted"
                Layout.alignment: Qt.AlignVCenter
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
                        else if (followNewest.checked) {
                            currentIndex = 0
                            positionViewAtBeginning()
                            page.rememberSelection()
                        }
                    }
                }
                EmptyState {
                    anchors.centerIn: parent
                    width: Math.max(0, parent.width - 24)
                    visible: historyList.count === 0
                    iconName: "history"
                    title: App.historyModel.count > 0 ? qsTr("No matching lines") : qsTr("No lines yet")
                    description: App.historyModel.count > 0
                        ? qsTr("Try another search, provider or session filter.")
                        : qsTr("Start translating to keep a transcript here.")
                    actionText: App.historyModel.count > 0 ? qsTr("Clear filters") : qsTr("Open console")
                    onActionClicked: {
                        if (App.historyModel.count > 0) {
                            App.historyFilter.setSearchText("")
                            App.historyFilter.setProviderFilter("all")
                            App.historyFilter.setSessionOnly(false)
                        } else {
                            App.setCurrentPage(0)
                        }
                    }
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

                    Card {
                        Layout.fillWidth: true
                        visible: App.dictPanelVisible || App.dictResults.length > 0
                        DictionaryPanel {
                            id: historyDictionaryPanel
                            objectName: "historyDictionaryPanel"
                            Layout.fillWidth: true
                            showDivider: false
                            onCloseRequested: {
                                App.closeDictionaryPanel()
                                App.clearDictResults()
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: qsTr("Line")
                        subtitle: page.hasSelection
                            ? page.selected.time + " · " + page.selected.provider + " · " + (page.selected.engine || qsTr("ocr"))
                              + (page.selected.latency > 0 ? " · " + page.selected.latency + qsTr(" ms") : "")
                            : qsTr("Select a line from the transcript")
                        TextArea {
                            id: historySourceArea
                            Layout.fillWidth: true
                            implicitHeight: contentHeight + topPadding + bottomPadding
                            visible: page.hasSelection
                            Accessible.role: Accessible.EditableText
                            Accessible.name: qsTr("History source line")
                            Accessible.description: qsTr("Read-only original text")
                            Accessible.focusable: true
                            activeFocusOnTab: true
                            readOnly: true
                            selectByMouse: true
                            padding: 0
                            textFormat: TextEdit.PlainText
                            text: page.selected.src || ""
                            color: Colors.colors.textSecondary
                            selectionColor: Colors.colors.accent
                            selectedTextColor: Colors.colors.onAccent
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBody
                            wrapMode: TextEdit.Wrap
                            background: null
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 1
                            visible: page.hasSelection
                            color: Colors.colors.divider
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: page.hasSelection && !!page.selected.edited
                            spacing: 6
                            ChipLabel {
                                objectName: "historyEditedBadge"
                                text: qsTr("Edited override")
                                tone: "accent"
                            }
                            Text {
                                Layout.fillWidth: true
                                text: qsTr("Stored in translation memory")
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontMicro
                            }
                        }
                        TextArea {
                            objectName: "historyTranslationText"
                            Layout.fillWidth: true
                            implicitHeight: contentHeight + topPadding + bottomPadding
                            visible: page.hasSelection && !page.editingTranslation
                            Accessible.role: Accessible.EditableText
                            Accessible.name: qsTr("History translation")
                            Accessible.description: qsTr("Read-only translated text")
                            Accessible.focusable: true
                            activeFocusOnTab: true
                            readOnly: true
                            selectByMouse: true
                            padding: 0
                            textFormat: TextEdit.PlainText
                            text: page.selected.dst || ""
                            color: Colors.colors.textPrimary
                            selectionColor: Colors.colors.accent
                            selectedTextColor: Colors.colors.onAccent
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontTitle2
                            font.weight: Font.Medium
                            wrapMode: TextEdit.Wrap
                            background: null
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
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                AppButton {
                                    objectName: "historySaveOverrideButton"
                                    text: qsTr("Save override")
                                    iconName: "check"
                                    variant: "primary"
                                    compact: true
                                    onClicked: page.saveEdit()
                                }
                                AppButton {
                                    objectName: "historyCancelOverrideButton"
                                    text: qsTr("Cancel")
                                    variant: "ghost"
                                    compact: true
                                    onClicked: page.cancelEdit()
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("Saves a translation memory override for this source line.")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    wrapMode: Text.Wrap
                                }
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
                        Flow {
                            Layout.fillWidth: true
                            spacing: 6
                            AppButton {
                                text: qsTr("Copy translation")
                                iconName: "copy"
                                variant: "secondary"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.copyText(page.selected.dst)
                            }
                            AppButton {
                                text: qsTr("Copy source")
                                iconName: "copy"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.copyText(page.selected.src)
                            }
                            AppButton {
                                text: qsTr("Copy both")
                                iconName: "copy"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.copyText((page.selected.src || "") + "\n" + (page.selected.dst || ""))
                            }
                            AppButton {
                                text: qsTr("Speak")
                                iconName: "play"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.speakText(
                                    App.ttsTarget === "source"
                                    ? page.selected.src : page.selected.dst)
                            }
                            AppButton {
                                text: qsTr("Re-translate")
                                iconName: "refresh-cw"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection && !App.busy
                                onClicked: App.retranslateText(page.selected.src)
                            }
                            AppButton {
                                objectName: "historyEditTranslationButton"
                                text: page.editingTranslation ? qsTr("Editing…") : qsTr("Edit translation")
                                iconName: "settings"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection && !page.editingTranslation
                                onClicked: page.beginEdit()
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            AppButton {
                                text: qsTr("Lookup")
                                iconName: "search"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: {
                                    var sel = (historySourceArea.selectedText || "").trim()
                                    App.lookupWord(sel || page.selected.src)
                                }
                            }
                            Item { Layout.fillWidth: true }
                            AppButton {
                                text: qsTr("Delete line")
                                iconName: "trash-2"
                                variant: "ghostDanger"
                                compact: true
                                enabled: page.hasSelection && historyList.currentIndex >= 0
                                onClicked: App.historyFilter.removeAt(historyList.currentIndex)
                            }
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
