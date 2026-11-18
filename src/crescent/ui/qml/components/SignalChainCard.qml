import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root

    property string stage: ""
    property string value: "0"
    property string unit: " ms"
    property bool hasValue: true
    property string note: ""
    property bool active: false

    implicitHeight: 74
    radius: Colors.metrics.radiusMd
    color: Colors.colors.mantle
    border.width: 1
    border.color: Colors.colors.border

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.denseCardPadding
        spacing: 4

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Rectangle {
                implicitWidth: 6
                implicitHeight: 6
                radius: 3
                color: Colors.colors.accent
            }
            Text {
                text: root.stage
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontMicro
                font.weight: Font.Bold
                font.letterSpacing: 1.5
                Layout.fillWidth: true
                elide: Text.ElideRight
            }
        }

        RowLayout {
            spacing: 4
            Text {
                text: root.hasValue ? root.value : "—"
                color: root.hasValue ? Colors.colors.textPrimary : Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontValue
                font.weight: Font.Bold
                Layout.alignment: Qt.AlignBottom
            }
            Text {
                visible: root.hasValue && root.unit !== ""
                text: root.unit
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontChip
                Layout.alignment: Qt.AlignBottom
                Layout.bottomMargin: 2
            }
            Item { Layout.fillWidth: true }
        }

        Text {
            visible: root.note !== ""
            text: root.note
            color: Colors.colors.textMuted
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontChip
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
    }
}
