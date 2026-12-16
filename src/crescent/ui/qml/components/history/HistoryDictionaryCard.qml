import QtQuick
import QtQuick.Layouts
import Crescent 1.0
import ".."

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
