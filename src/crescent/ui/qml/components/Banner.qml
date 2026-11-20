import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root
    property string tone: "info"
    property string text: ""
    property string actionText: ""
    property int textAlign: Text.AlignLeft
    signal actionClicked()
    signal dismissed()

    implicitHeight: 44
    radius: Colors.metrics.radiusSm
    color: {
        if (tone === "danger") return Colors.colors.dangerSoft
        if (tone === "warning") return Colors.colors.warningSoft
        return Colors.colors.infoSoft
    }
    border.width: 1
    border.color: {
        if (tone === "danger") return Colors.colors.danger
        if (tone === "warning") return Colors.colors.warning
        return Colors.colors.info
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8

        IconImage {
            name: root.tone === "danger" ? "alert-triangle" : "info"
            color: root.tone === "danger" ? Colors.colors.danger
                                          : (root.tone === "warning" ? Colors.colors.warning : Colors.colors.info)
            size: 16
            Layout.alignment: Qt.AlignVCenter
        }
        Text {
            text: root.text
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontSmall
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            horizontalAlignment: root.textAlign
            Layout.alignment: Qt.AlignVCenter
            Layout.fillWidth: true
        }
        AppButton {
            visible: root.actionText !== ""
            text: root.actionText
            variant: "ghost"
            onClicked: root.actionClicked()
        }
        IconButton {
            iconName: "x"
            tooltip: "Dismiss"
            onClicked: root.dismissed()
        }
    }
}
