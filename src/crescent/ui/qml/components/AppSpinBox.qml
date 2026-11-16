import QtQuick
import QtQuick.Controls
import Crescent 1.0

SpinBox {
    id: root

    implicitHeight: 36
    implicitWidth: 110
    locale: Qt.locale("C")
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: Colors.colors.inputBg
        border.width: 1
        border.color: root.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
    }
}
