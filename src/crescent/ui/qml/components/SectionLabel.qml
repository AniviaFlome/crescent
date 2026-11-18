import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root

    property string text: ""
    default property alias rightSlot: rightRow.data

    spacing: 8
    Layout.fillWidth: true

    Text {
        text: root.text
        color: Colors.colors.textMuted
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontMicro
        font.weight: Font.Bold
        font.letterSpacing: 2
        Layout.alignment: Qt.AlignVCenter
    }

    RowLayout {
        id: rightRow
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
        spacing: 8
    }
}
