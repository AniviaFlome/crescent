import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root

    implicitHeight: Colors.metrics.statusBarHeight
    color: Colors.colors.mantle

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        spacing: 8

        StatusDot { state: App.running ? "active" : "idle" }
        Text {
            text: App.running ? (App.stage === "idle" ? "Running" : App.stage) : "Paused"
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
        }
        Text {
            text: App.captureBackend ? "· " + App.captureBackend : ""
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
        }

        Item { Layout.fillWidth: true }

        Text {
            text: "F8 OCR once · F9 pause · Ctrl+K palette"
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
        }
        Text {
            text: "v" + App.version
            color: Colors.colors.textMuted
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontCaption
        }
    }
}
