import QtQuick
import QtQuick.Controls
import Crescent 1.0

SettingRow {
    id: overrideRow
    required property string fieldKey
    property int minimum: 0
    property int maximum: 100
    property int increment: 1
    property int scaleFactor: 1
    property string unit: ""

    resetKey: fieldKey
    resetTarget: "profile"
    description: unit

    AppSpinBox {
        id: overrideSpin
        editable: true
        from: overrideRow.minimum
        to: overrideRow.maximum
        stepSize: overrideRow.increment
        Accessible.name: overrideRow.label
        function syncValue() {
            var raw = Number(App.profileEditor.effectiveValues[overrideRow.fieldKey])
            if (isFinite(raw))
                value = Math.round(raw * overrideRow.scaleFactor)
        }
        Component.onCompleted: syncValue()
        Connections {
            target: App.profileEditor
            function onValuesChanged() { overrideSpin.syncValue() }
        }
        textFromValue: function(value, locale) {
            return overrideRow.scaleFactor === 1 ? String(value)
                : (value / overrideRow.scaleFactor).toFixed(overrideRow.scaleFactor === 100 ? 2 : 1)
        }
        valueFromText: function(text, locale) {
            var cleaned = String(text).replace(/[^\d.-]/g, "")
            if (cleaned === "" || cleaned === "-" || cleaned === "." || cleaned === "-.")
                return value
            var n = Number(cleaned)
            return isFinite(n) ? Math.round(n * overrideRow.scaleFactor) : value
        }
        onValueModified: App.profileEditor.setValue(overrideRow.fieldKey, value / overrideRow.scaleFactor)
    }
}
