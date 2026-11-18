import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Item {
    id: root

    property string text: ""
    default property alias rightSlot: rightRow.children

    // Fixed row height so every column starts its content at the same y,
    // regardless of whether a trailing chip is visible.
    implicitHeight: 24
    Layout.fillWidth: true

    Text {
        id: label
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        text: root.text
        color: Colors.colors.textMuted
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontMicro
        font.weight: Font.Bold
        font.letterSpacing: 0.8
        renderType: Text.NativeRendering
    }

    Row {
        id: rightRow
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
    }
}
