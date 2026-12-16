import QtQuick
import QtQuick.Layouts
import Crescent 1.0
import ".."

RowLayout {
    id: root

    property bool hasSelection: false
    property bool canDelete: false
    signal lookupRequested()
    signal deleteRequested()

    Layout.fillWidth: true
    spacing: 6
    AppButton {
        text: qsTranslate("HistoryPage", "Lookup")
        iconName: "search"
        variant: "ghost"
        compact: true
        enabled: root.hasSelection
        onClicked: root.lookupRequested()
    }
    Item { Layout.fillWidth: true }
    AppButton {
        text: qsTranslate("HistoryPage", "Delete line")
        iconName: "trash-2"
        variant: "ghostDanger"
        compact: true
        enabled: root.hasSelection && root.canDelete
        onClicked: root.deleteRequested()
    }
}
