import QtQuick
import Crescent 1.0

// Settings-bound numeric SpinBox that stays synced across Revert/Reset and
// supports optional scaling (e.g. scaleFactor: 100 for 0..1 floats).
AppSpinBox {
    id: root
    property string configKey: ""
    property real scaleFactor: 1
    property real fallbackValue: 0

    editable: true

    function sync() {
        if (root.configKey === "")
            return
        var raw = App.settings.values[root.configKey]
        var num = (raw === undefined || raw === null || raw === "") ? root.fallbackValue : Number(raw)
        if (!isFinite(num))
            num = root.fallbackValue
        var next = Math.round(num * root.scaleFactor)
        next = Math.max(root.from, Math.min(root.to, next))
        if (root.value !== next)
            root.value = next
    }

    Component.onCompleted: root.sync()
    onConfigKeyChanged: root.sync()
    onValueModified: {
        if (root.configKey === "")
            return
        var out = root.scaleFactor === 1 ? root.value : (root.value / root.scaleFactor)
        App.settings.setValue(root.configKey, out)
    }

    Connections {
        target: App.settings
        function onValuesChanged() { root.sync() }
    }
}
