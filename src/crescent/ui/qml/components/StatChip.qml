import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root

    property string label: ""
    property string value: ""
    property string iconName: ""
    property color valueColor: Colors.colors.textPrimary
    property color fgIcon: Colors.colors.textMuted

    height: Colors.metrics.chipHeight
    implicitWidth: row.implicitWidth + 20
    radius: height / 2
    color: Colors.colors.surface0

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6

        IconImage {
            visible: root.iconName !== ""
            name: root.iconName
            color: root.fgIcon
            size: 12
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            visible: root.label !== ""
            text: root.label
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontMicro
            font.weight: Font.Bold
            font.letterSpacing: 1
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            visible: root.value !== ""
            text: root.value
            color: root.valueColor
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontChip
            font.weight: Font.Bold
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
