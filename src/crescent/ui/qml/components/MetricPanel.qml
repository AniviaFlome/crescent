import QtQuick
import QtQuick.Layouts
import Crescent 1.0

// Borderless metric cell: the console wraps four of these in one bordered
// strip with hairline dividers (reference structure), so the cell itself
// carries no chrome.
Item {
    id: root

    property string label: ""
    property string value: ""
    property color valueColor: Colors.colors.textPrimary
    property string caption: ""
    property real barValue: -1        // 0..1; negative hides the bar
    property color barColor: Colors.colors.accent
    default property alias extra: extraRow.data

    implicitHeight: col.implicitHeight + Colors.metrics.denseCardPadding * 2
    Layout.fillWidth: true
    Layout.fillHeight: true

    ColumnLayout {
        id: col
        anchors.fill: parent
        anchors.margins: Colors.metrics.denseCardPadding
        spacing: 6

        Text {
            text: root.label
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontMicro
            font.weight: Font.Bold
            font.letterSpacing: 0.8
            renderType: Text.NativeRendering
            Layout.fillWidth: true
            elide: Text.ElideRight
        }

        Text {
            visible: root.value !== ""
            text: root.value
            color: root.value === "—" ? Colors.colors.textMuted : root.valueColor
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontTitle2
            font.weight: Font.DemiBold
            renderType: Text.NativeRendering
        }

        ColumnLayout {
            id: extraRow
            spacing: 6
            Layout.fillWidth: true
        }

        Rectangle {
            visible: root.barValue >= 0
            Layout.fillWidth: true
            implicitHeight: 3
            radius: 1.5
            color: Colors.colors.divider

            Rectangle {
                width: Math.max(0, Math.min(1, root.barValue)) * parent.width
                height: parent.height
                radius: parent.radius
                color: root.barColor
                Behavior on width {
                    NumberAnimation {
                        duration: Colors.motionDuration(120)
                        easing.type: Easing.OutCubic
                    }
                }
            }
        }

        Item {
            Layout.fillHeight: true
        }

        Text {
            visible: root.caption !== ""
            text: root.caption
            color: Colors.colors.textMuted
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontMicro
            renderType: Text.NativeRendering
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
    }
}
