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

    implicitHeight: Math.max(44, contentRow.implicitHeight + 16)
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
        id: contentRow
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        anchors.topMargin: 8
        anchors.bottomMargin: 8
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
            horizontalAlignment: root.textAlign
            Layout.alignment: Qt.AlignVCenter
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppButton {
            visible: root.actionText !== ""
            text: root.actionText
            variant: "ghost"
            compact: true
            onClicked: root.actionClicked()
        }
        IconButton {
            iconName: "x"
            tooltip: qsTr("Dismiss")
            onClicked: root.dismissed()
        }
    }
}
