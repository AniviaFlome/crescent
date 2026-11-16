import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root
    default property alias control: controlHost.data
    property string label: ""
    property string description: ""
    property string keywords: ""

    Layout.fillWidth: true
    spacing: Colors.metrics.spacing12

    ColumnLayout {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: 2

        Text {
            text: root.label
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontBody
            font.weight: Font.Medium
            Layout.fillWidth: true
        }
        Text {
            text: root.description
            visible: root.description !== ""
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
    }

    RowLayout {
        id: controlHost
        spacing: Colors.metrics.spacing8
        Layout.alignment: Qt.AlignVCenter
    }
}
