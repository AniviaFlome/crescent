import QtQuick
import Crescent 1.0

// Settings-bound Slider that stays synced across Revert/Reset.
AppSlider {
    id: root
    property string configKey: ""
    property real fallbackValue: 0
    property int decimals: 0

    function sync() {
        if (root.configKey === "")
            return
        var raw = App.settings.values[root.configKey]
        var num = (raw === undefined || raw === null || raw === "") ? root.fallbackValue : Number(raw)
        if (!isFinite(num))
            num = root.fallbackValue
        var clamped = Math.max(root.from, Math.min(root.to, num))
        if (Math.abs(root.value - clamped) > 0.0001)
            root.value = clamped
    }

    Component.onCompleted: root.sync()
    onConfigKeyChanged: root.sync()
    onMoved: {
        if (root.configKey === "")
            return
        var factor = Math.pow(10, root.decimals)
        var rounded = root.decimals > 0 ? Math.round(root.value * factor) / factor : Math.round(root.value)
        App.settings.setValue(root.configKey, rounded)
    }

    Connections {
        target: App.settings
        function onValuesChanged() { root.sync() }
    }
}
