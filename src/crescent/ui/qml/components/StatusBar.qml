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

        StatusDot {
            state: App.running ? "active" : "idle"
            Layout.alignment: Qt.AlignVCenter
        }
        Text {
            text: App.running ? (App.stage === "idle" ? "Running" : App.stage) : "Paused"
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            Layout.alignment: Qt.AlignVCenter
        }

        Item { Layout.fillWidth: true }

        Text {
            text: "F8 OCR · F9 pause · F10 overlay"
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            Layout.alignment: Qt.AlignVCenter
        }
        Text {
            text: "v" + App.version
            color: Colors.colors.textMuted
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontCaption
        }
    }
}
