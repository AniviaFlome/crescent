import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root
    property string name: ""
    property string backend: ""
    property string time: ""
    property string state: "idle"

    Layout.fillWidth: true
    spacing: Colors.metrics.spacing8

    StatusDot { state: root.state }
    Text {
        text: root.name
        color: Colors.colors.textPrimary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontSmall
        Layout.fillWidth: true
    }
    Text {
        text: root.backend
        color: Colors.colors.textSecondary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        elide: Text.ElideRight
        Layout.maximumWidth: 96
    }
    Text {
        text: root.time
        color: Colors.colors.textMuted
        font.family: Colors.monoFamily
        font.pixelSize: Colors.metrics.fontCaption
    }
}
