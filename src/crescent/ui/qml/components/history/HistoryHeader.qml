import QtQuick
import QtQuick.Layouts
import Crescent 1.0
import ".."

PageHeader {
    id: root

    property bool filterActive: false
    property int filteredCount: 0
    signal clearRequested()

    title: qsTranslate("HistoryPage", "History")
    subtitle: qsTranslate("HistoryPage", "Search the transcript or select a line to copy it.")
    AppButton {
        text: qsTranslate("HistoryPage", "Config folder")
        iconName: "folder-open"
        variant: "ghost"
        onClicked: App.openConfigFolder()
    }
    AppButton {
        visible: root.filterActive
        text: qsTranslate("HistoryPage", "Export filtered")
        iconName: "download"
        variant: "ghost"
        enabled: root.filteredCount > 0
        onClicked: App.exportFilteredHistoryDialog()
    }
    AppButton {
        text: qsTranslate("HistoryPage", "Export all")
        iconName: "download"
        variant: "secondary"
        enabled: App.historyModel.count > 0
        onClicked: App.exportHistoryDialog()
    }
    AppButton {
        text: qsTranslate("HistoryPage", "Clear all")
        iconName: "trash-2"
        variant: "ghostDanger"
        enabled: App.historyModel.count > 0
        onClicked: root.clearRequested()
    }
}
