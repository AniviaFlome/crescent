import QtQuick
import QtQuick.Controls
import Crescent 1.0

AbstractButton {
    id: root
    property string swatchColor: "#ffffff"
    property string label: ""
    property bool selected: false

    implicitWidth: 28
    implicitHeight: 28
    padding: 0
    hoverEnabled: true
    activeFocusOnTab: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: root.label !== "" ? (qsTr("Accent color ") + root.label) : qsTr("Accent color")
    Accessible.checkable: true
    Accessible.checked: root.selected
    Accessible.focusable: true

    function activate() {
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

    background: Item {
        Rectangle {
            anchors.centerIn: parent
            width: 24
            height: 24
            radius: 12
            color: root.swatchColor
            border.width: root.selected ? 2 : 1
            border.color: root.selected ? Colors.colors.textPrimary : Colors.colors.border
        }
        Rectangle {
            anchors.fill: parent
            radius: 14
            color: "transparent"
            border.width: 2
            border.color: Colors.colors.accent
            visible: root.visualFocus
        }
    }

    contentItem: Item {
        IconImage {
            visible: root.selected
            name: "check"
            color: Colors.colors.onAccent
            size: 12
            anchors.centerIn: parent
        }
    }

    HoverHandler {
        cursorShape: Qt.PointingHandCursor
    }

    ToolTip.visible: root.hovered && root.label !== ""
    ToolTip.text: root.label
    ToolTip.delay: 400
}
