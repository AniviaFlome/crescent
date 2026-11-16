import QtQuick
import QtQuick.Controls
import Crescent 1.0

ScrollBar {
    id: root

    policy: ScrollBar.AsNeeded

    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: 3
        color: root.pressed ? Colors.colors.accent : Colors.colors.surface2
        opacity: root.active ? 1.0 : 0.55
    }

    background: Rectangle {
        color: "transparent"
    }
}
