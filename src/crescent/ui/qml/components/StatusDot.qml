import QtQuick
import Crescent 1.0

Rectangle {
    id: root
    property string state: "idle"

    implicitWidth: 8
    implicitHeight: 8
    radius: 4
    color: {
        if (state === "ok" || state === "active") return Colors.colors.success
        if (state === "down") return Colors.colors.danger
        if (state === "checking") return Colors.colors.warning
        return Colors.colors.overlay1
    }

    SequentialAnimation on opacity {
        id: pulse
        running: root.state === "active" && !Colors.reducedMotion
        loops: Animation.Infinite
        onRunningChanged: {
            if (!running)
                root.opacity = 1.0
        }
        NumberAnimation { to: 0.35; duration: Colors.motionDuration(600) }
        NumberAnimation { to: 1.0; duration: Colors.motionDuration(600) }
    }
}
