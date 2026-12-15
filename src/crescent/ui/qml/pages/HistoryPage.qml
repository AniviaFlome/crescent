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

    function rememberSelection() {
        var e = App.historyFilter.entryAt(historyList.currentIndex)
        if (e && e.src !== undefined) {
            page.selectedTimestamp = Number(e.timestamp || 0)
            page.selectedSrc = String(e.src)
        } else {
            page.selectedTimestamp = -1
            page.selectedSrc = ""
        }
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
            title: "History"
            subtitle: "Search the transcript or select a line to copy it."
            AppButton {
                text: "Config folder"
                iconName: "folder-open"
                variant: "ghost"
                onClicked: App.openConfigFolder()
            }
            AppButton {
                visible: page.filterActive
                text: "Export filtered"
                iconName: "download"
                variant: "ghost"
                enabled: historyList.count > 0
                onClicked: App.exportFilteredHistoryDialog()
            }
            AppButton {
                text: "Export all"
                iconName: "download"
                variant: "secondary"
                enabled: App.historyModel.count > 0
                onClicked: App.exportHistoryDialog()
            }
            AppButton {
                text: "Clear all"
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
                placeholderText: "Search source or translation… (Ctrl+F)"
                text: App.historyFilter.searchText
                onTextEdited: App.historyFilter.setSearchText(text)
                Accessible.name: "Search history"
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
                    tooltip: "Clear search"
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
                    return name === "all" ? "All providers" : Labels.option(name)
                }
                Accessible.name: "Filter by provider"
                onActivated: App.historyFilter.setProviderFilter(model[currentIndex])
            }
            AppSwitch {
                id: sessionOnlySwitch
                Layout.alignment: Qt.AlignVCenter
                text: "This session"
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
                text: "Follow newest"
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
                    model: App.historyFilter
                    ScrollBar.vertical: AppScrollBar {}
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
                    title: App.historyModel.count > 0 ? "No matching lines" : "No lines yet"
                    description: App.historyModel.count > 0
                        ? "Try another search, provider or session filter."
                        : "Start translating to keep a transcript here."
                    actionText: App.historyModel.count > 0 ? "Clear filters" : "Open console"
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
                        visible: App.dictResults.length > 0
                        title: "Dictionary" + (App.dictQuery ? " · " + App.dictQuery : "")
                        subtitle: "Lookup results for the selected or queried text"
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Text {
                                Layout.fillWidth: true
                                text: (App.dictResults.length > 0
                                       && (App.dictResults[0].source || "") !== "")
                                      ? "Source: " + App.dictResults[0].source : ""
                                color: Colors.colors.textMuted
                                font.family: Colors.monoFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                wrapMode: Text.Wrap
                            }
                            AppButton {
                                text: "Hide"
                                iconName: "x"
                                variant: "ghost"
                                compact: true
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
                                    visible: !!(modelData.furigana || "")
                                    Layout.fillWidth: true
                                    text: modelData.furigana || ""
                                    color: Colors.colors.accent
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    wrapMode: Text.Wrap
                                }
                                Text {
                                    visible: (modelData.tokens || []).length > 0
                                    Layout.fillWidth: true
                                    text: (modelData.tokens || []).map(function(t) {
                                        return (t.surface || "") + (t.reading && t.reading !== t.surface
                                            ? "(" + t.reading + ")" : "")
                                    }).join(" · ")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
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
                                Text {
                                    visible: (modelData.parts || []).length > 0
                                           || (modelData.source || "") !== ""
                                    Layout.fillWidth: true
                                    text: ((modelData.parts || []).join(", ")
                                           + ((modelData.parts || []).length > 0
                                              && (modelData.source || "") !== "" ? " · " : "")
                                           + (modelData.source || ""))
                                    color: Colors.colors.textMuted
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    wrapMode: Text.Wrap
                                }
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: "Line"
                        subtitle: page.hasSelection
                            ? page.selected.time + " · " + page.selected.provider + " · " + (page.selected.engine || "ocr")
                              + (page.selected.latency > 0 ? " · " + page.selected.latency + " ms" : "")
                            : "Select a line from the transcript"
                        TextArea {
                            id: historySourceArea
                            Layout.fillWidth: true
                            implicitHeight: contentHeight + topPadding + bottomPadding
                            visible: page.hasSelection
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
                        TextArea {
                            Layout.fillWidth: true
                            implicitHeight: contentHeight + topPadding + bottomPadding
                            visible: page.hasSelection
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
                                text: "Copy translation"
                                iconName: "copy"
                                variant: "secondary"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.copyText(page.selected.dst)
                            }
                            AppButton {
                                text: "Copy source"
                                iconName: "copy"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.copyText(page.selected.src)
                            }
                            AppButton {
                                text: "Copy both"
                                iconName: "copy"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.copyText((page.selected.src || "") + "\n" + (page.selected.dst || ""))
                            }
                            AppButton {
                                text: "Speak"
                                iconName: "play"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.speakText(
                                    App.ttsTarget === "source"
                                    ? page.selected.src : page.selected.dst)
                            }
                            AppButton {
                                text: "Re-translate"
                                iconName: "refresh-cw"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection && !App.busy
                                onClicked: App.retranslateText(page.selected.src)
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            AppButton {
                                text: "Lookup"
                                iconName: "search"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: {
                                    var sel = (historySourceArea.selectedText || "").trim()
                                    App.lookupWord(sel || page.selected.src)
                                }
                            }
                            AppButton {
                                text: "Send to Anki"
                                iconName: "upload"
                                variant: "ghost"
                                compact: true
                                enabled: page.hasSelection
                                onClicked: App.sendLineToAnki(page.selected.src, page.selected.dst)
                            }
                            Item { Layout.fillWidth: true }
                            AppButton {
                                text: "Delete line"
                                iconName: "trash-2"
                                variant: "ghostDanger"
                                compact: true
                                enabled: page.hasSelection && historyList.currentIndex >= 0
                                onClicked: App.historyFilter.removeAt(historyList.currentIndex)
                            }
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: clearDialog
        title: "Clear all history?"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(420, page.width - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        implicitHeight: 240
        contentItem: Text {
            id: clearMessage
            width: clearDialog.availableWidth
            text: "Delete all " + App.historyModel.count + " transcript lines, including lines hidden by filters? This cannot be undone. Export first if you need a copy."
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
        }
        onAccepted: App.clearHistory()
    }
}
