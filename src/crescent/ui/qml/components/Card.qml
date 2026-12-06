import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root
    default property alias content: body.data
    property string title: ""
    property string subtitle: ""
    property int padding: Colors.metrics.spacing16
    property color cardColor: Colors.colors.cardBg
    property bool bordered: true

    implicitHeight: layout.implicitHeight + padding * 2
    radius: Colors.metrics.radiusMd
    color: cardColor
    border.width: root.bordered ? 1 : 0
    border.color: Colors.colors.border

    ColumnLayout {
        id: layout
        anchors.fill: parent
        anchors.margins: root.padding
        spacing: Colors.metrics.spacing12

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            visible: root.title !== ""

            Text {
                text: root.title
                wrapMode: Text.Wrap
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontTitle3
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

        ColumnLayout {
            id: body
            Layout.fillWidth: true
            spacing: Colors.metrics.spacing12
        }
    }
}
