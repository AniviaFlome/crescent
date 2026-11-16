import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root
    property string display: ""
    property string status: "unknown"
    property string detail: ""

    Layout.fillWidth: true
    spacing: Colors.metrics.spacing8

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
}
