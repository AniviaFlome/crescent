import QtQuick
import QtQuick.Controls
import Crescent 1.0

Button {
    id: root
    property string iconName: ""
    property string tooltip: ""
    property int iconSize: 18

    implicitWidth: 32
    implicitHeight: 32
    padding: 0
    hoverEnabled: true
    opacity: enabled ? 1 : 0.4
    Accessible.name: tooltip

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.down ? Colors.colors.surface1
               : (root.hovered ? Colors.colors.cardHover : "transparent")
        border.width: root.visualFocus ? 1 : 0
        border.color: Colors.colors.accent
    }

    contentItem: Item {
        anchors.fill: parent

        IconImage {
            name: root.iconName
            color: root.hovered ? Colors.colors.textPrimary : Colors.colors.textSecondary
            size: root.iconSize
            anchors.centerIn: parent
        }
    }

    ToolTip.visible: root.hovered && root.tooltip !== ""
    ToolTip.text: root.tooltip
    ToolTip.delay: 500
}
