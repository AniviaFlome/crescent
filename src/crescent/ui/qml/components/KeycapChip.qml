import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root

    property string key: ""
    property string label: ""

    spacing: 6
    Layout.alignment: Qt.AlignVCenter

    Rectangle {
        implicitWidth: keyText.implicitWidth + 12
        implicitHeight: 18
        radius: 3
        color: Colors.colors.surface0
        border.width: 1
        border.color: Colors.colors.border

        Text {
            id: keyText
            anchors.centerIn: parent
            text: root.key
            color: Colors.colors.textSecondary
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontMicro
            font.weight: Font.Bold
            renderType: Text.NativeRendering
        }
    }

    Text {
        visible: root.label !== ""
        text: root.label
        color: Colors.colors.textMuted
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontMicro
        renderType: Text.NativeRendering
        Layout.alignment: Qt.AlignVCenter
    }
}
