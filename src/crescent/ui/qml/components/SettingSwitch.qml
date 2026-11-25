import QtQuick
import Crescent 1.0

// Settings-bound switch that re-syncs when App.settings emits valuesChanged
// (Revert, Reset defaults, row reset), preventing Qt's imperative toggle from
// leaving stale UI state.
AppSwitch {
    id: root
    property string configKey: ""

    function sync() {
        if (root.configKey === "")
            return
        var next = !!App.settings.values[root.configKey]
        if (root.checked !== next)
            root.checked = next
    }

    Component.onCompleted: root.sync()
    onConfigKeyChanged: root.sync()
    onToggled: {
        if (root.configKey !== "")
            App.settings.setValue(root.configKey, root.checked)
    }

    Connections {
        target: App.settings
        function onValuesChanged() { root.sync() }
    }
}
