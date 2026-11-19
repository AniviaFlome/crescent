import QtQuick
import QtQuick.Controls
import Crescent 1.0

ComboBox {
    id: root

    // Optional value -> label mapping for models whose ids are not
    // user-facing (e.g. "graphite" -> "Graphite").
    property var displayFor: null

    implicitHeight: 36
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    hoverEnabled: true

    displayText: {
        var cur = currentText
        return root.displayFor ? root.displayFor(cur) : cur
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: Colors.colors.inputBg
        border.width: 1
        border.color: root.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
    }

    contentItem: Text {
        leftPadding: 12
        rightPadding: 30
        text: root.displayText
        color: Colors.colors.textPrimary
        font: root.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    indicator: IconImage {
        x: root.width - width - 10
        y: (root.height - height) / 2
        name: "chevron-down"
        color: Colors.colors.textSecondary
        size: 16
    }

    delegate: ItemDelegate {
        id: itemDelegate
        width: root.width
        height: 28

        contentItem: Text {
            text: root.displayFor ? root.displayFor(modelData) : modelData
            color: Colors.colors.textPrimary
            font: root.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 4
            color: itemDelegate.hovered ? Colors.colors.cardHover : "transparent"
        }
    }

    popup: Popup {
        y: root.height + 4
        width: root.width
        padding: 4

        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusSm
            border.width: 1
            border.color: Colors.colors.border
        }

        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }
    }
}
