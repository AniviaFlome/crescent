import QtQuick
import Crescent 1.0

Rectangle {
    id: root
    property string text: ""

    implicitWidth: Math.min(480, label.implicitWidth + 32)
    implicitHeight: 40
    radius: Colors.metrics.radiusSm
    color: Colors.colors.mantle
    border.width: 1
    border.color: Colors.colors.border
    opacity: 0
    visible: opacity > 0

    function show(message) {
        root.text = message
        root.opacity = 1
        hideTimer.restart()
    }

    Text {
        id: label
        anchors.centerIn: parent
        width: parent.width - 24
        text: root.text
        color: Colors.colors.textPrimary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontSmall
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
    }

    Timer {
        id: hideTimer
        interval: 2400
        onTriggered: root.opacity = 0
    }

    Behavior on opacity {
        NumberAnimation { duration: 160 }
    }
}
