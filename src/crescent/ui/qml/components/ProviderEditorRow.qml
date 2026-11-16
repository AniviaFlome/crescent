import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root
    property int row: 0
    property string display: ""
    property string status: "unknown"
    property string detail: ""
    property bool enabled: true

    signal moveUp()
    signal moveDown()
    signal remove()
    signal toggle(bool enabled)

    Layout.fillWidth: true
    spacing: 6

    StatusDot {
        state: root.status === "ok" ? "ok"
             : root.status === "checking" ? "checking"
             : root.status === "down" ? "down" : "idle"
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 0

        Text {
            text: root.display
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontSmall
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        Text {
            text: root.detail
            visible: root.detail !== ""
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
    }

    IconButton {
        iconName: "arrow-up"
        tooltip: "Move up"
        onClicked: root.moveUp()
    }
    IconButton {
        iconName: "arrow-down"
        tooltip: "Move down"
        onClicked: root.moveDown()
    }
    AppSwitch {
        checked: root.enabled
        onToggled: root.toggle(checked)
    }
    IconButton {
        iconName: "trash-2"
        tooltip: "Remove"
        onClicked: root.remove()
    }
}
