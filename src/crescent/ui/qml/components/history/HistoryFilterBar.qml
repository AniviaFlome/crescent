import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import ".."
import "../Labels.js" as Labels

RowLayout {
    id: root
    Layout.fillWidth: true
    Layout.rightMargin: Colors.metrics.spacing12
    spacing: Colors.metrics.spacing8

    property alias followNewest: followNewestSwitch.checked
    property bool filterActive: false
    property int filteredCount: 0
    property int totalCount: 0
    signal followNewestActivated()

    function focusSearch() {
        historySearchField.forceActiveFocus()
        historySearchField.selectAll()
    }

    function clearSearchIfFocused() {
        if (historySearchField.activeFocus && historySearchField.text !== "") {
            App.historyFilter.setSearchText("")
            historySearchField.text = ""
            return true
        }
        return false
    }

    AppTextField {
        id: historySearchField
        Layout.fillWidth: true
        Layout.minimumWidth: 160
        Layout.maximumWidth: 360
        rightPadding: historySearchField.text.length > 0 ? 32 : 12
        placeholderText: qsTranslate("HistoryPage", "Search source or translation… Ctrl+F")
        text: App.historyFilter.searchText
        onTextEdited: App.historyFilter.setSearchText(text)
        Accessible.name: qsTranslate("HistoryPage", "Search history")
        Accessible.description: qsTranslate("HistoryPage", "Filter history by source or translation; Escape clears")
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
            tooltip: qsTranslate("HistoryPage", "Clear search")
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
            return name === "all" ? qsTranslate("HistoryPage", "All providers") : Labels.option(name)
        }
        Accessible.name: qsTranslate("HistoryPage", "Filter by provider")
        onActivated: App.historyFilter.setProviderFilter(model[currentIndex])
    }
    AppSwitch {
        id: sessionOnlySwitch
        Layout.alignment: Qt.AlignVCenter
        text: qsTranslate("HistoryPage", "This session")
        checked: App.historyFilter.sessionOnly
        onToggled: App.historyFilter.setSessionOnly(checked)
        Connections {
            target: App.historyFilter
            function onChanged() { sessionOnlySwitch.checked = App.historyFilter.sessionOnly }
        }
    }
    AppSwitch {
        id: followNewestSwitch
        Layout.alignment: Qt.AlignVCenter
        text: qsTranslate("HistoryPage", "Follow newest")
        checked: true
        onToggled: {
            if (checked)
                root.followNewestActivated()
        }
    }
    Item { Layout.fillWidth: true }
    Badge {
        text: root.filteredCount + " / " + root.totalCount
        tone: root.filterActive ? "accent" : "muted"
        Layout.alignment: Qt.AlignVCenter
    }
}
