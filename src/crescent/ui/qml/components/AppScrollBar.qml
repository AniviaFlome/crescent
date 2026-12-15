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

    property color thumbColor: Colors.colors.overlay0

    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: 3
        color: root.pressed ? Colors.colors.accent : root.thumbColor
        opacity: root.active ? 1.0 : 0.72

        Behavior on color {
            ColorAnimation {
                duration: Colors.motionDuration(120)
                easing.type: Easing.OutCubic
            }
        }
    }

    background: Rectangle {
        color: "transparent"
    }
}
