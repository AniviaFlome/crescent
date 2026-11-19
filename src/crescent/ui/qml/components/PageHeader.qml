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

    Rectangle {
        visible: root.title !== ""
        implicitWidth: 3
        implicitHeight: 22
        radius: 1.5
        color: Colors.colors.accent
        Layout.alignment: Qt.AlignVCenter
    }

    ColumnLayout {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
        spacing: 1

        Text {
            text: root.title
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontTitle3
            font.weight: Font.Bold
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
