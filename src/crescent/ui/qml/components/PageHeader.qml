import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root
    default property alias actions: actionsRow.data
    property string title: ""
    property string subtitle: ""

    Layout.fillWidth: true
    spacing: Colors.metrics.spacing12

    ColumnLayout {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
        spacing: 2

        Text {
            text: root.title
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontTitle1
            font.weight: Font.DemiBold
            Layout.fillWidth: true
        }
        Text {
            text: root.subtitle
            visible: root.subtitle !== ""
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontSmall
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
    }

    RowLayout {
        id: actionsRow
        spacing: Colors.metrics.spacing8
        Layout.alignment: Qt.AlignTop | Qt.AlignRight
        Layout.topMargin: 2
    }
}
