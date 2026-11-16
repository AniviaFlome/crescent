import QtQuick
import QtQuick.Controls
import Crescent 1.0

TextField {
    id: root

    implicitHeight: 36
    leftPadding: 12
    rightPadding: 12
    color: Colors.colors.textPrimary
    placeholderTextColor: Colors.colors.textMuted
    selectionColor: Colors.colors.accent
    selectedTextColor: Colors.colors.onAccent
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    selectByMouse: true

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: Colors.colors.inputBg
        border.width: 1
        border.color: root.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
    }
}
