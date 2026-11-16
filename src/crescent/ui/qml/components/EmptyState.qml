import QtQuick
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    id: root
    property string iconName: "image"
    property string title: ""
    property string description: ""
    property string actionText: ""
    signal actionClicked()

    spacing: Colors.metrics.spacing8
    Layout.alignment: Qt.AlignHCenter

    IconImage {
        name: root.iconName
        color: Colors.colors.textMuted
        size: 32
        Layout.alignment: Qt.AlignHCenter
    }
    Text {
        text: root.title
        color: Colors.colors.textPrimary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontTitle3
        font.weight: Font.DemiBold
        Layout.alignment: Qt.AlignHCenter
    }
    Text {
        text: root.description
        color: Colors.colors.textSecondary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontBody
        wrapMode: Text.Wrap
        horizontalAlignment: Text.AlignHCenter
        Layout.alignment: Qt.AlignHCenter
        Layout.maximumWidth: 340
    }
    AppButton {
        visible: root.actionText !== ""
        text: root.actionText
        variant: "secondary"
        Layout.alignment: Qt.AlignHCenter
        onClicked: root.actionClicked()
    }
}
