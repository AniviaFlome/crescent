import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ItemDelegate {
    id: root
    width: ListView.view ? ListView.view.width : 0
    height: 64
    hoverEnabled: true

    readonly property bool selected: ListView.view ? ListView.view.currentIndex === index : false

    onClicked: {
        if (ListView.view)
            ListView.view.currentIndex = index
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.selected || root.hovered ? Colors.colors.cardHover : "transparent"
    }

    contentItem: ColumnLayout {
        spacing: 2

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Text {
                text: model.time
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontCaption
            }
            Item { Layout.fillWidth: true }
            Badge { text: model.provider; tone: "muted" }
        }

        Text {
            text: model.src
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            elide: Text.ElideRight
            maximumLineCount: 1
            Layout.fillWidth: true
        }
        Text {
            text: model.dst
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontSmall
            elide: Text.ElideRight
            maximumLineCount: 1
            Layout.fillWidth: true
        }
    }
}
