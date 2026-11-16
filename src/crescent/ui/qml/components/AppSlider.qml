import QtQuick
import QtQuick.Controls
import Crescent 1.0

Slider {
    id: root

    implicitHeight: 24

    background: Rectangle {
        x: root.leftPadding
        y: root.topPadding + (root.availableHeight - height) / 2
        width: root.availableWidth
        height: 4
        radius: 2
        color: Colors.colors.surface2

        Rectangle {
            width: root.visualPosition * parent.width
            height: parent.height
            radius: 2
            color: Colors.colors.accent
        }
    }

    handle: Rectangle {
        x: root.leftPadding + root.visualPosition * (root.availableWidth - width)
        y: root.topPadding + (root.availableHeight - height) / 2
        width: 16
        height: 16
        radius: 8
        color: Colors.colors.accent
        border.width: 2
        border.color: Colors.colors.base
    }
}
