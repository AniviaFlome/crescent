import QtQuick
import Crescent 1.0

// Settings-bound ComboBox that stays synced across Revert/Reset/external edits.
AppComboBox {
    id: root
    property string configKey: ""
    property string fallbackValue: ""
    property bool firstItemIsEmpty: false
    property bool firstItemIsAuto: false
    property bool secondItemIsAuto: false
    signal settingActivated(string value)

    function sync() {
        if (root.configKey === "" || !root.model || root.model.length === 0)
            return
        var raw = App.settings.values[root.configKey]
        var v = (raw === undefined || raw === null) ? root.fallbackValue : String(raw)
        if (root.firstItemIsEmpty && v === "") {
            root.currentIndex = 0
            return
        }
        if (root.secondItemIsAuto && v.toLowerCase() === "auto") {
            root.currentIndex = 1
            return
        }
        if (root.firstItemIsAuto && (!v || v.toLowerCase() === "auto")) {
            root.currentIndex = 0
            return
        }
        var idx = root.model.indexOf(v)
        root.currentIndex = idx >= 0 ? idx : 0
    }

    Component.onCompleted: root.sync()
    onConfigKeyChanged: root.sync()
    onModelChanged: root.sync()
    onActivated: {
        if (root.configKey === "")
            return
        var chosen = root.model[root.currentIndex]
        if (root.firstItemIsEmpty && root.currentIndex === 0)
            chosen = ""
        else if (root.secondItemIsAuto && root.currentIndex === 1)
            chosen = "auto"
        else if (root.firstItemIsAuto && root.currentIndex === 0)
            chosen = "auto"
        App.settings.setValue(root.configKey, chosen)
        root.settingActivated(String(chosen))
    }

    Connections {
        target: App.settings
        function onValuesChanged() { root.sync() }
    }
}
