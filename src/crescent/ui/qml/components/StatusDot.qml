import QtQuick
import Crescent 1.0

Rectangle {
    id: root
    property string state: "idle"

    implicitWidth: 8
    implicitHeight: 8
    radius: 4
    color: {
        if (state === "ok") return Colors.colors.success
        if (state === "active") return Colors.colors.accent
        if (state === "down") return Colors.colors.danger
        if (state === "checking") return Colors.colors.warning
        return Colors.colors.overlay1
    }

    SequentialAnimation on opacity {
        running: root.state === "active"
        loops: Animation.Infinite
        NumberAnimation { to: 0.35; duration: 600 }
        NumberAnimation { to: 1.0; duration: 600 }
    }
}
