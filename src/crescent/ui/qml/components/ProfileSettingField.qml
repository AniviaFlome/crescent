import QtQuick
import QtQuick.Controls
import Crescent 1.0

// Profile text override that writes into the profile draft while typing
// (the profile Save button must not depend on focus leaving the field).
AppTextField {
    id: root

    property string fieldKey: ""
    property bool trimmed: false

    function sync() {
        var v = root.fieldKey === "" ? "" : App.profileEditor.values[root.fieldKey]
        v = (v === undefined || v === null) ? "" : String(v)
        if (root.text !== v)
            root.text = v
    }

    Component.onCompleted: root.sync()
    onFieldKeyChanged: root.sync()
    onTextEdited: {
        if (root.fieldKey === "")
            return
        App.profileEditor.setValue(root.fieldKey,
            root.trimmed ? root.text.trim() : root.text)
    }

    Connections {
        target: App.profileEditor
        function onValuesChanged() { root.sync() }
    }
}
