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
    // 0..1 share of the pipeline budget, drawn as a micro-meter; -1 hides it.
    property real meter: -1

    implicitHeight: 82
    radius: Colors.metrics.radiusMd
    color: Colors.colors.cardBg
    border.width: 1
    border.color: Colors.colors.border
    clip: true

    // Reference corner accent: a small amber L hugging the top-left edge.
    Rectangle {
        width: 14
        height: 2
        color: Colors.colors.accent
        anchors.top: parent.top
        anchors.left: parent.left
    }
    Rectangle {
        width: 2
        height: 14
        color: Colors.colors.accent
        anchors.top: parent.top
        anchors.left: parent.left
    }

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
                color: root.active ? Colors.colors.accent : Colors.colors.overlay1
                opacity: root.active ? 1 : 0.6

                SequentialAnimation on opacity {
                    running: root.active
                    loops: Animation.Infinite
                    NumberAnimation { to: 0.35; duration: 600 }
                    NumberAnimation { to: 1.0; duration: 600 }
                }
            }
            Text {
                text: root.stage
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontMicro
                font.weight: Font.Bold
                font.letterSpacing: 0.8
                renderType: Text.NativeRendering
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
                renderType: Text.NativeRendering
                Layout.alignment: Qt.AlignBottom
            }
            Text {
                visible: root.hasValue && root.unit !== ""
                text: root.unit
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
                renderType: Text.NativeRendering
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
            font.pixelSize: Colors.metrics.fontMicro
            renderType: Text.NativeRendering
            elide: Text.ElideRight
            Layout.fillWidth: true
        }

        Item {
            visible: root.meter >= 0
            Layout.fillWidth: true
            implicitHeight: 4

            Rectangle {
                anchors.fill: parent
                radius: 2
                color: Colors.colors.divider

                Rectangle {
                    width: Math.max(0, Math.min(1, root.meter)) * parent.width
                    height: parent.height
                    radius: parent.radius
                    color: Colors.colors.accent
                    Behavior on width {
                        NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
                    }
                }
            }
        }
    }
}
