import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ItemDelegate {
    id: root
    property string iconName: ""
    property string label: ""
    property bool active: false
    property bool collapsed: false

    implicitHeight: 42
        Accessible.name: label
        ToolTip.visible: hovered && collapsed
        ToolTip.text: label
        ToolTip.delay: 400
    leftPadding: 14
    rightPadding: 12
    hoverEnabled: true

    contentItem: RowLayout {
        spacing: root.collapsed ? 0 : 10


        IconImage {
            name: root.iconName
            color: root.active ? Colors.colors.accent : Colors.colors.textSecondary
            size: 18
            Layout.alignment: root.collapsed ? Qt.AlignHCenter | Qt.AlignVCenter : Qt.AlignVCenter
        }
        Text {
            visible: !root.collapsed
            text: root.label
            color: root.active ? Colors.colors.textPrimary : Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontBody
            font.weight: root.active ? Font.Medium : Font.Normal
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
        }
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.active ? Colors.colors.accentFaint
                             : (root.hovered ? Colors.colors.cardHover : "transparent")
        border.width: root.visualFocus ? 1 : 0
        border.color: Colors.colors.accent

    }
}
