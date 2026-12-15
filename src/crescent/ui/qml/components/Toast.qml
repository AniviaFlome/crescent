import QtQuick
import Crescent 1.0

Rectangle {
    id: root
    property string text: ""
    signal expired()

    implicitWidth: Math.min(480, Math.max(160, label.implicitWidth + 32))
    implicitHeight: Math.max(40, label.implicitHeight + 16)
    radius: Colors.metrics.radiusSm
    color: Colors.colors.mantle
    border.width: 1
    border.color: Colors.colors.border
    opacity: 0
    visible: opacity > 0
    Accessible.role: Accessible.AlertMessage
    Accessible.name: root.text
    Accessible.description: qsTr("Notification")

    function show(message) {
        root.text = message
        root.opacity = 1
        hideTimer.interval = Math.min(4500, Math.max(2400, 1800 + String(message).length * 25))
        hideTimer.restart()
    }

    Text {
        id: label
        anchors.centerIn: parent
        width: Math.min(448, root.width - 24)
        text: root.text
        color: Colors.colors.textPrimary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontSmall
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        maximumLineCount: 3
        elide: Text.ElideRight
    }

    Timer {
        id: hideTimer
        interval: 2400
        onTriggered: {
            root.opacity = 0
            expireTimer.restart()
        }
    }

    Timer {
        id: expireTimer
        interval: 180
        onTriggered: {
            if (root.opacity === 0)
                root.expired()
        }
    }

    Behavior on opacity {
        NumberAnimation { duration: Colors.motionDuration(160) }
    }
}
