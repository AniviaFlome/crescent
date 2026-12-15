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
    activeFocusOnTab: true
    opacity: root.enabled ? 1.0 : 0.55
    Accessible.role: Accessible.ComboBox
    Accessible.name: root.displayText
    Accessible.description: qsTr("Use arrow keys to change the selection")
    Accessible.focusable: true

    displayText: {
        var cur = currentText
        return root.displayFor ? root.displayFor(cur) : cur
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.enabled ? Colors.colors.inputBg : Colors.colors.surface0
        border.width: (root.activeFocus || root.visualFocus) ? 2 : 1
        border.color: (root.activeFocus || root.visualFocus) ? Colors.colors.accent
                      : (root.hovered && root.enabled ? Colors.colors.borderStrong : Colors.colors.inputBorder)
    }

    contentItem: Text {
        leftPadding: 12
        rightPadding: 30
        text: root.displayText
        color: root.enabled ? Colors.colors.textPrimary : Colors.colors.textMuted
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
        width: ListView.view ? ListView.view.width : Math.max(0, root.width - 8)
        height: 28
        activeFocusOnTab: true
        Accessible.role: Accessible.ListItem
        Accessible.name: root.displayFor ? root.displayFor(modelData) : String(modelData)
        Accessible.checkable: true
        Accessible.checked: root.currentIndex === index
        Accessible.focusable: true

        contentItem: Text {
            text: root.displayFor ? root.displayFor(modelData) : modelData
            color: Colors.colors.textPrimary
            font: root.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 4
            color: (itemDelegate.highlighted || itemDelegate.hovered)
                   ? Colors.colors.cardHover : "transparent"
        }
    }

    popup: Popup {
        y: root.height + 4
        width: root.width
        padding: 4
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusSm
            border.width: 1
            border.color: Colors.colors.border
            Accessible.role: Accessible.Dialog
            Accessible.name: qsTr("Options")
        }

        contentItem: ListView {
            clip: true
            implicitHeight: Math.min(contentHeight, 280)
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }
    }
}
