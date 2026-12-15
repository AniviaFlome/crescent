import QtQuick
import QtQuick.Controls
import Crescent 1.0

CheckBox {
    id: root

    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    hoverEnabled: true
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.name: root.text
    Accessible.checkable: true
    Accessible.checked: root.checked
    Accessible.focusable: true

    function activate() {
        if (!root.enabled)
            return
        root.checked = !root.checked
        root.toggled()
        root.clicked()
    }

    Keys.onReturnPressed: function(event) {
        root.activate()
        event.accepted = true
    }
    Keys.onEnterPressed: function(event) {
        root.activate()
        event.accepted = true
    }

    indicator: Rectangle {
        implicitWidth: 18
        implicitHeight: 18
        radius: 4
        color: root.checked ? Colors.colors.accent : Colors.colors.inputBg
        border.width: root.visualFocus ? 2 : 1
        border.color: root.visualFocus ? Colors.colors.accent
                      : (root.checked ? Colors.colors.accent : Colors.colors.inputBorder)

        IconImage {
            visible: root.checked
            name: "check"
            color: Colors.colors.onAccent
            size: 12
            anchors.centerIn: parent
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
