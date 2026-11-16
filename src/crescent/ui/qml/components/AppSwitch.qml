import QtQuick
import QtQuick.Controls
import Crescent 1.0

Switch {
    id: root

    implicitHeight: 24
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    hoverEnabled: true

    indicator: Rectangle {
        implicitWidth: 40
        implicitHeight: 22
        radius: 11
        color: root.checked ? Colors.colors.accent : Colors.colors.surface2

        Rectangle {
            x: root.checked ? parent.width - width - 2 : 2
            y: 2
            width: 18
            height: 18
            radius: 9
            color: root.checked ? Colors.colors.onAccent : Colors.colors.textSecondary

            Behavior on x {
                NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
            }
        }
        Behavior on color {
            ColorAnimation { duration: 120 }
        }
    }

    contentItem: Text {
        text: root.text
        color: Colors.colors.textPrimary
        font: root.font
        leftPadding: root.indicator.width + 8
        verticalAlignment: Text.AlignVCenter
    }
}
