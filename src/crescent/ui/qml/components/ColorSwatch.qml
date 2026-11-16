import QtQuick
import Crescent 1.0

Rectangle {
    id: root
    property string swatchColor: "#ffffff"
    property bool selected: false
    signal clicked()

    implicitWidth: 24
    implicitHeight: 24
    radius: 12
    color: root.swatchColor
    border.width: root.selected ? 2 : 1
    border.color: root.selected ? Colors.colors.textPrimary : Colors.colors.border

    IconImage {
        visible: root.selected
        name: "check"
        color: Colors.colors.base
        size: 12
        anchors.centerIn: parent
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
