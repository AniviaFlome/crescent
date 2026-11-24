import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

Item {
    id: page

    property int selectionRevision: 0
    readonly property var selected: {
        // Proxy rows can change without either the count or current index changing.
        var revision = page.selectionRevision
        var count = historyList.count
        var sourceCount = App.historyModel.count
        return App.historyFilter.entryAt(historyList.currentIndex)
    }
    readonly property bool hasSelection: selected.src !== undefined

    Connections {
        target: App.historyFilter
        function onChanged() {
            // Newest-first: index 0 is the latest line.
            historyList.currentIndex = historyList.count === 0 ? -1
                : (followNewest.checked ? 0 : Math.max(0, Math.min(historyList.currentIndex, historyList.count - 1)))
            page.selectionRevision++
        }
    }
    Connections {
        target: App.historyModel
        function onChanged() { page.selectionRevision++ }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing16
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "History"
            subtitle: "Search the transcript or select a line to copy it."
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
                variant: "danger"
                enabled: App.historyModel.count > 0
                onClicked: clearDialog.open()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.rightMargin: Colors.metrics.spacing12
            spacing: Colors.metrics.spacing8
            AppTextField {
                Layout.preferredWidth: 230
                placeholderText: "Search source or translation…"
                text: App.historyFilter.searchText
                onTextEdited: App.historyFilter.setSearchText(text)
                Accessible.name: "Search history"
            }
            AppComboBox {
                Layout.preferredWidth: 150
                model: {
                    var names = ["all"].concat(App.providerNames)
                    var active = App.historyFilter.providerFilter
                    if (names.indexOf(active) < 0)
                        names.push(active)
                    return names
                }
                currentIndex: Math.max(0, model.indexOf(App.historyFilter.providerFilter))
                displayFor: function(name) {
                    return name === "all" ? "All providers" : Labels.option(name)
                }
                Accessible.name: "Filter by provider"
                onActivated: App.historyFilter.setProviderFilter(model[currentIndex])
            }
            AppSwitch {
                Layout.alignment: Qt.AlignVCenter
                text: "This session"
                checked: App.historyFilter.sessionOnly
                onToggled: App.historyFilter.setSessionOnly(checked)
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
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.preferredWidth: Math.min(340, page.width * 0.4)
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
                    model: App.historyFilter
                    ScrollBar.vertical: AppScrollBar {}
                    delegate: HistoryDelegate {
                        onClicked: {
                            historyList.currentIndex = index
                            followNewest.checked = index === 0
                        }
                    }
                    onCountChanged: {
                        if (count === 0)
                            currentIndex = -1
                        else if (followNewest.checked) {
                            currentIndex = 0
                            positionViewAtBeginning()
                        }
                    }
                }
                EmptyState {
                    anchors.centerIn: parent
                    width: parent.width - 24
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

            ScrollView {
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
                        title: "Line"
                        subtitle: page.hasSelection
                            ? page.selected.time + " · " + page.selected.provider + " · " + (page.selected.engine || "ocr")
                              + (page.selected.latency > 0 ? " · " + page.selected.latency + " ms" : "")
                            : "Select a line from the transcript"
                        TextArea {
                            Layout.fillWidth: true
                            implicitHeight: contentHeight + topPadding + bottomPadding
                            visible: page.hasSelection
                            readOnly: true
                            selectByMouse: true
                            textFormat: TextEdit.PlainText
                            text: page.selected.src || ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBody
                            wrapMode: TextEdit.Wrap
                            background: null
                        }
                        TextArea {
                            Layout.fillWidth: true
                            implicitHeight: contentHeight + topPadding + bottomPadding
                            visible: page.hasSelection
                            readOnly: true
                            selectByMouse: true
                            textFormat: TextEdit.PlainText
                            text: page.selected.dst || ""
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontTitle2
                            font.weight: Font.Medium
                            wrapMode: TextEdit.Wrap
                            background: null
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            AppButton {
                                text: "Copy source"
                                iconName: "copy"
                                variant: "ghost"
                                enabled: page.hasSelection
                                onClicked: App.copyText(page.selected.src)
                            }
                            AppButton {
                                text: "Copy translation"
                                iconName: "copy"
                                variant: "secondary"
                                enabled: page.hasSelection
                                onClicked: App.copyText(page.selected.dst)
                            }
                            AppButton {
                                text: "Re-translate"
                                iconName: "refresh-cw"
                                variant: "ghost"
                                enabled: page.hasSelection && !App.busy
                                onClicked: App.retranslateText(page.selected.src)
                            }
                            AppButton {
                                text: "Speak"
                                iconName: "play"
                                variant: "ghost"
                                enabled: page.hasSelection
                                onClicked: App.speakText(
                                    App.settings.values.tts_target === "source"
                                    ? page.selected.src : page.selected.dst)
                            }
                            AppButton {
                                text: "Lookup"
                                iconName: "search"
                                variant: "ghost"
                                enabled: page.hasSelection
                                onClicked: {
                                    App.lookupWord(page.selected.src)
                                    App.setCurrentPage(0)
                                }
                            }
                            AppButton {
                                text: "Send to Anki"
                                iconName: "upload"
                                variant: "ghost"
                                enabled: page.hasSelection
                                onClicked: App.sendLineToAnki(page.selected.src, page.selected.dst)
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Transcript"
                        subtitle: "Stored in the config folder as history.jsonl. Export and Clear apply to all lines, not just filtered results."
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            Badge {
                                text: historyList.count + " shown / " + App.historyModel.count + " total"
                                tone: "muted"
                            }
                            AppButton {
                                text: "Open config folder"
                                iconName: "folder-open"
                                variant: "ghost"
                                onClicked: App.openConfigFolder()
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
