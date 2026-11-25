import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root

    implicitHeight: Colors.metrics.statusBarHeight
    color: Colors.colors.crust
    Layout.fillWidth: true

    Rectangle {
        anchors.top: parent.top
        width: parent.width
        height: 1
        color: Colors.colors.border
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        spacing: 8

        StatusDot {
            state: App.running ? (App.busy ? "active" : "ok") : "idle"
        }
        Text {
            text: App.running ? (App.stage === "idle" ? "Running" : App.stage) : "Paused"
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontChip
            renderType: Text.NativeRendering
            Layout.alignment: Qt.AlignVCenter
        }
        Rectangle {
            implicitWidth: 1
            implicitHeight: 12
            color: Colors.colors.surface2
        }
        Text {
            text: App.portalPinned
                  ? ("portal: " + (App.portalSourceTitle || App.portalSourceType || "pinned"))
                  : (App.portalAvailable ? "portal ready" : "grim/mss fallback")
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontChip
            renderType: Text.NativeRendering
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignVCenter
        }

        KeycapChip {
            key: App.shortcuts.capture || ""
            label: "capture"
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.pause || ""
            label: "pause"
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.overlay || ""
            label: "overlay"
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.palette || ""
            label: "commands"
            visible: key !== ""
        }
        Text {
            text: "v" + App.version
            color: Colors.colors.textMuted
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontChip
            renderType: Text.NativeRendering
            Layout.alignment: Qt.AlignVCenter
        }
    }
}
