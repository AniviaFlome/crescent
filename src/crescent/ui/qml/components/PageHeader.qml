import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root
    default property alias actions: actionsRow.data
    property string title: ""
    property string subtitle: ""

    Layout.fillWidth: true
    spacing: 12
    Layout.bottomMargin: 4

    ColumnLayout {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
        spacing: 2

        Text {
            text: root.title
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontTitle2
            font.weight: Font.DemiBold
            Layout.fillWidth: true
        }
        Text {
            text: root.subtitle
            visible: root.subtitle !== ""
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontSmall
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
    }

    RowLayout {
        id: actionsRow
        spacing: 8
        Layout.alignment: Qt.AlignTop | Qt.AlignRight
        // Match the scrollable card column, which reserves the scrollbar gutter.
        Layout.rightMargin: Colors.metrics.spacing12
        Layout.topMargin: 2
    }
}
