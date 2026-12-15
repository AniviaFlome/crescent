import QtQuick
import QtQuick.Controls
import Crescent 1.0

Menu {
    id: root

    padding: 4
    implicitWidth: 250
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    delegate: AppMenuItem {}

    background: Rectangle {
        color: Colors.colors.mantle
        radius: Colors.metrics.radiusSm
        border.width: 1
        border.color: Colors.colors.border
    }
}
