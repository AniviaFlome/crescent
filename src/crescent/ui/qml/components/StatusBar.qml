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
                var parts = []
                if (App.inputMode === "clipboard") {
                    parts.push("Clipboard watch")
                } else if (App.inputMode === "hook" || App.hookAttached) {
                    parts.push(App.hookAttached ? ("Hook: " + (App.hookBackendActive || "Active")) : "Text hook")
                } else {
                    parts.push(App.portalPinned
                        ? ("Portal: " + (App.portalSourceTitle || App.portalSourceType || "Pinned"))
                        : (App.portalAvailable ? "Portal ready" : "Grim/MSS fallback"))
                    parts.push(App.ocrAutoMode === "trigger" ? "Manual trigger"
                        : (App.ocrAutoMode === "period" ? "Periodic" : "Analysis"))
                }
                return parts.join(" · ")
            }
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
            label: qsTr("Capture")
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.pause || ""
            label: qsTr("Pause")
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.overlay || ""
            label: qsTr("Overlay")
            visible: key !== ""
        }
        KeycapChip {
            key: App.shortcuts.palette || ""
            label: qsTr("Commands")
            visible: key !== ""
        }
    }
}
