import QtQuick
import QtQuick.Layouts
import Crescent 1.0

// Masked API-key input with an explicit reveal toggle. The value is written
// to the settings draft on every keystroke (see SettingTextField).
RowLayout {
    id: root

    property string configKey: ""
    property int fieldWidth: 240
    property bool revealed: false

    spacing: 6

    SettingTextField {
        Layout.preferredWidth: root.fieldWidth
        configKey: root.configKey
        secret: !root.revealed
        trimmed: true
    }

    IconButton {
        iconName: root.revealed ? "eye-off" : "eye"
        tooltip: root.revealed ? "Hide API key" : "Show API key"
        onClicked: root.revealed = !root.revealed
    }
}
