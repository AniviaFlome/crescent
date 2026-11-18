import QtQuick
import Crescent 1.0

Rectangle {
    id: root

    property string text: ""
    property string iconName: ""
    property string tone: "muted"   // muted | accent | success | warning | danger | info
    property bool mono: false

    readonly property color fg: {
        if (tone === "accent") return Colors.colors.accent
        if (tone === "success") return Colors.colors.success
        if (tone === "warning") return Colors.colors.warning
        if (tone === "danger") return Colors.colors.danger
        if (tone === "info") return Colors.colors.info
        return Colors.colors.textSecondary
    }

    height: Colors.metrics.chipHeight
    implicitWidth: row.implicitWidth + 12
    radius: 3
    color: Qt.rgba(fg.r, fg.g, fg.b, 0.06)
    border.width: 1
    border.color: Qt.rgba(fg.r, fg.g, fg.b, 0.35)

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 5

        IconImage {
            visible: root.iconName !== ""
            name: root.iconName
            color: root.fg
            size: 12
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            visible: root.text !== ""
            text: root.text
            color: root.fg
            font.family: root.mono ? Colors.monoFamily : Colors.fontFamily
            font.pixelSize: root.mono ? Colors.metrics.fontMicro : Colors.metrics.fontMicro
            font.weight: Font.Bold
            font.letterSpacing: root.mono ? 0 : 0.8
            renderType: Text.NativeRendering
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
