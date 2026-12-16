import QtQuick
import QtQuick.Layouts
import Crescent 1.0

HotkeyField {
    id: field
    required property string fieldKey
    property string accessibleLabel: ""

    Layout.preferredWidth: 210
    label: accessibleLabel
    sequence: App.settings.values[fieldKey] || ""
    Connections {
        target: App.settings
        function onValuesChanged() {
            var v = App.settings.values[field.fieldKey] || ""
            if (field.sequence !== v)
                field.sequence = v
        }
    }
    onCaptured: function(sequence) {
        if ((App.settings.values[field.fieldKey] || "") !== sequence)
            App.settings.setValue(field.fieldKey, sequence)
    }
}
