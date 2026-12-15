import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root
    property int sourceWidth: 0
    property int sourceHeight: 0
    property var boxes: []
    property bool showBoxes: true
    property string placeholder: qsTr("No capture yet")
    property int revision: 0
    property color boxColor: Colors.colors.accent
    property int boxWidth: 1

    color: Colors.colors.base
    radius: Colors.metrics.radiusSm
    border.width: 1
    border.color: Colors.colors.border
    clip: true

    Image {
        id: image
        anchors.fill: parent
        anchors.margins: 1
        fillMode: Image.PreserveAspectFit
        source: root.sourceWidth > 0 ? "image://capture/last?" + root.revision : ""
        cache: false
        asynchronous: true
    }

    Item {
        id: boxLayer
        objectName: "ocrBoxLayer"
        anchors.fill: image
        visible: root.showBoxes && root.sourceWidth > 0 && root.sourceHeight > 0

        readonly property real renderScale: Math.min(
            width / Math.max(1, root.sourceWidth),
            height / Math.max(1, root.sourceHeight))
        readonly property real offsetX: (width - root.sourceWidth * renderScale) / 2
        readonly property real offsetY: (height - root.sourceHeight * renderScale) / 2

        Repeater {
            model: root.boxes
            Rectangle {
                x: boxLayer.offsetX + modelData.x * boxLayer.renderScale
                y: boxLayer.offsetY + modelData.y * boxLayer.renderScale
                width: Math.max(1, modelData.w * boxLayer.renderScale)
                height: Math.max(1, modelData.h * boxLayer.renderScale)
                color: "transparent"
                border.width: root.boxWidth
                border.color: root.boxColor
                radius: 2
            }
        }
    }

    Repeater {
        model: 4
        Item {
            visible: root.sourceWidth === 0
            width: 16
            height: 16
            x: index % 2 === 0 ? 8 : root.width - width - 8
            y: index < 2 ? 8 : root.height - height - 8

            Rectangle {
                width: 16
                height: 2
                color: Colors.colors.accent
                y: index < 2 ? 0 : 14
            }
            Rectangle {
                width: 2
                height: 16
                color: Colors.colors.accent
                x: index % 2 === 0 ? 0 : 14
            }
        }
    }

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.max(0, parent.width - 48)
        visible: root.sourceWidth === 0
        spacing: 6

        IconImage {
            name: "image"
            color: Colors.colors.textMuted
            size: 28
            Layout.alignment: Qt.AlignHCenter
        }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: root.placeholder
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            Layout.alignment: Qt.AlignHCenter
        }
    }
}
