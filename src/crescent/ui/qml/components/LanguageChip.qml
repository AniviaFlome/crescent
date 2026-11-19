import QtQuick
import QtQuick.Controls
import Crescent 1.0

// Header language control: reads like the profile selector (28 px, input
// chrome) and opens the language popup instead of pretending to be a badge.
Rectangle {
    id: root

    property string text: ""
    signal clicked()

    implicitWidth: row.implicitWidth + 20
    implicitHeight: 28
    radius: Colors.metrics.radiusSm
    color: Colors.colors.inputBg
    border.width: 1
    border.color: area.containsMouse || root.activeFocus
                  ? Colors.colors.accent : Colors.colors.inputBorder

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6

        IconImage {
            name: "languages"
            color: Colors.colors.textSecondary
            size: 14
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: root.text
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontSmall
            font.weight: Font.DemiBold
            font.letterSpacing: 0.8
            renderType: Text.NativeRendering
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }

    ToolTip.visible: area.containsMouse
    ToolTip.text: "Change languages"
    ToolTip.delay: 500
}
