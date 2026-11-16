import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page

    property var selected: {
        var _count = App.historyModel.count
        return App.historyFilter.entryAt(historyList.currentIndex)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing24
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "History"
            subtitle: "Every translated line, saved automatically."
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Colors.metrics.spacing8

            AppTextField {
                Layout.preferredWidth: 260
                placeholderText: "Search history…"
                onTextChanged: App.historyFilter.setSearchText(text)
            }
            AppComboBox {
                Layout.preferredWidth: 150
                model: ["all"].concat(App.providerNames)
                currentIndex: Math.max(0, model.indexOf(App.historyFilter.providerFilter))
                onActivated: App.historyFilter.setProviderFilter(model[currentIndex])
            }
            AppSwitch {
                text: "This session"
                checked: App.historyFilter.sessionOnly
                onToggled: App.historyFilter.setSessionOnly(checked)
            }
            Item { Layout.fillWidth: true }
            AppButton {
                text: "Export"
                iconName: "download"
                variant: "secondary"
                onClicked: App.exportHistoryDialog()
            }
            AppButton {
                text: "Clear"
                iconName: "trash-2"
                variant: "danger"
                onClicked: App.clearHistory()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.preferredWidth: 380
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
                    spacing: 2
                    model: App.historyFilter

                    delegate: HistoryDelegate {}

                    Component.onCompleted: {
                        if (count > 0)
                            currentIndex = count - 1
                    }
                    onCountChanged: {
                        if (count > 0)
                            currentIndex = count - 1
                    }
                }

                EmptyState {
                    anchors.centerIn: parent
                    visible: historyList.count === 0
                    iconName: "history"
                    title: "No lines yet"
                    description: "Start a profile and Crescent will keep a transcript here."
                }
            }

            ScrollView {
                id: detailScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                ScrollBar.vertical: AppScrollBar {}

                ColumnLayout {
                    width: detailScroll.width - 16
                    spacing: Colors.metrics.spacing16

                    Card {
                        Layout.fillWidth: true
                        title: "Line"
                        subtitle: page.selected && page.selected.time
                                  ? page.selected.time + " · "
                                    + page.selected.provider + " · "
                                    + (page.selected.engine || "ocr")
                                  : "Select a line"

                        Text {
                            text: page.selected && page.selected.src ? page.selected.src : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBody
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            text: page.selected && page.selected.dst ? page.selected.dst : ""
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: 20
                            font.weight: Font.Medium
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            AppButton {
                                text: "Copy source"
                                iconName: "copy"
                                variant: "ghost"
                                enabled: page.selected && page.selected.src !== undefined
                                onClicked: App.copyText(page.selected.src)
                            }
                            AppButton {
                                text: "Copy translation"
                                iconName: "copy"
                                variant: "ghost"
                                enabled: page.selected && page.selected.dst !== undefined
                                onClicked: App.copyText(page.selected.dst)
                            }
                            Item { Layout.fillWidth: true }
                            AppButton {
                                text: "Open in Live"
                                iconName: "activity"
                                variant: "secondary"
                                onClicked: App.setCurrentPage(0)
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: "Session"
                        subtitle: "History is stored in ~/.config/crescent/history.jsonl"

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Badge {
                                text: App.historyModel.count + " lines"
                                tone: "muted"
                            }
                            Badge {
                                text: App.providerNames.length + " providers"
                                tone: "accent"
                            }
                            Item { Layout.fillWidth: true }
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
}
