import QtQuick
import Crescent 1.0

Rectangle {
    id: root
    property string text: ""
    property string tone: "muted"

    implicitHeight: 20
    implicitWidth: label.implicitWidth + 14
    radius: 4
    clip: true
    color: {
        if (tone === "accent") return Colors.colors.accentSoft
        if (tone === "success") return Colors.colors.successSoft
        if (tone === "warning") return Colors.colors.warningSoft
        if (tone === "danger") return Colors.colors.dangerSoft
        if (tone === "info") return Colors.colors.infoSoft
        return Colors.colors.mutedSoft
    }

    Text {
        id: label
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 7
        anchors.rightMargin: 7
        anchors.verticalCenter: parent.verticalCenter
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        text: root.text
        color: {
            if (root.tone === "accent") return Colors.colors.accent
            if (root.tone === "success") return Colors.colors.success
            if (root.tone === "warning") return Colors.colors.warning
            if (root.tone === "danger") return Colors.colors.danger
            if (root.tone === "info") return Colors.colors.info
            return Colors.colors.textSecondary
        }
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        font.weight: Font.DemiBold
    }
}
