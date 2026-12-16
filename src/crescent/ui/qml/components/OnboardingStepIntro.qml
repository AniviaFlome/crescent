import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    id: root
    property string title: ""
    property string description: ""

    Layout.fillWidth: true
    spacing: 10

    Text {
        Layout.fillWidth: true
        text: root.title
        color: Colors.colors.textPrimary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontBodyLarge
        font.weight: Font.DemiBold
    }
    Text {
        Layout.fillWidth: true
        text: root.description
        color: Colors.colors.textSecondary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontSmall
        wrapMode: Text.Wrap
    }
}
