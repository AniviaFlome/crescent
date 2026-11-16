import QtQuick
import QtQuick.Controls
import Crescent 1.0

MenuItem {
    id: root

    implicitHeight: 32
    hoverEnabled: true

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
        color: root.hovered ? Colors.colors.cardHover : "transparent"
    }
}
