import QtQuick
import QtQuick.Controls
import Crescent 1.0

ScrollBar {
    id: root
    objectName: "appScrollBar"

    policy: ScrollBar.AsNeeded
    visible: policy === ScrollBar.AlwaysOn || (policy === ScrollBar.AsNeeded && size < 1.0)
    padding: 0
    implicitWidth: horizontal ? 100 : 6
    implicitHeight: horizontal ? 6 : 100
    x: horizontal || !parent ? 0 : parent.width - width
    y: horizontal && parent ? parent.height - height : 0
    width: horizontal && parent ? parent.width : implicitWidth
    height: !horizontal && parent ? parent.height : implicitHeight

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
