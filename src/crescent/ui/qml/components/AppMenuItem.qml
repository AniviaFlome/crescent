import QtQuick
import QtQuick.Controls
import Crescent 1.0

MenuItem {
    id: root

    implicitHeight: 32
    hoverEnabled: true
    activeFocusOnTab: true
    Accessible.role: Accessible.MenuItem
    Accessible.name: root.text
    Accessible.focusable: true
    Accessible.checkable: root.checkable
    Accessible.checked: root.checked

    contentItem: Text {
        text: root.text
        color: Colors.colors.textPrimary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontBody
        leftPadding: 12
        rightPadding: 12
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    background: Rectangle {
        radius: 4
        color: (root.highlighted || root.hovered || root.visualFocus)
               ? Colors.colors.cardHover : "transparent"
        border.width: root.visualFocus ? 1 : 0
        border.color: Colors.colors.accent
    }
}
