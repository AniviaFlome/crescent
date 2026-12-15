import QtQuick
import QtQuick.Controls
import Crescent 1.0

// Settings input that writes straight into the draft while typing.
//
// Commit-on-editingFinished loses the edit when the user clicks Save
// directly: buttons do not take click focus, so the field never finishes
// editing — and Save stays disabled because the draft is still clean.
AppTextField {
    id: root

    property string configKey: ""
    property bool secret: false
    // Hex colors and API keys must not carry stray spaces.
    property bool trimmed: false

    echoMode: root.secret ? TextInput.Password : TextInput.Normal
    placeholderText: root.secret ? qsTr("API key") : ""

    function value() {
        var v = root.configKey === "" ? "" : App.settings.values[root.configKey]
        return (v === undefined || v === null) ? "" : String(v)
    }

    function sync() {
        var v = root.value()
        if (root.text !== v)
            root.text = v
    }

    Component.onCompleted: root.sync()
    onConfigKeyChanged: root.sync()
    onTextEdited: {
        if (root.configKey === "")
            return
        var v = (root.trimmed || root.secret) ? root.text.trim() : root.text
        App.settings.setValue(root.configKey, v)
    }

    Connections {
        target: App.settings
        function onValuesChanged() { root.sync() }
    }
}
