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
            text: {
                if (!App.running) return "Paused"
                if (App.stage === "idle") return "Running"
                if (App.stage === "ocr") return "OCR"
                return App.stage ? (App.stage.charAt(0).toUpperCase() + App.stage.slice(1)) : "Running"
            }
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
                  ? ("Portal: " + (App.portalSourceTitle || App.portalSourceType || "Pinned"))
                  : (App.portalAvailable ? "Portal ready" : "Grim/MSS fallback")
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
            label: "Capture"
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.pause || ""
            label: "Pause"
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.overlay || ""
            label: "Overlay"
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.palette || ""
            label: "Commands"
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
