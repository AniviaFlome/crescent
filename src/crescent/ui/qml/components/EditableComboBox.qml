import QtQuick
import QtQuick.Controls
import Crescent 1.0

// ComboBox that also accepts a free-form tag (Ollama model names). The
// non-editable AppComboBox is the default elsewhere; this variant exposes a
// real editor so a discoverable list and a custom value are one control.
ComboBox {
    id: root

    property string value: ""
    property string placeholderText: ""
    signal valueEdited(string text)

    editable: true
    implicitHeight: 36
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    hoverEnabled: true
    selectTextByMouse: true

    function syncFromValue() {
        var v = (root.value === undefined || root.value === null) ? "" : String(root.value)
        if (root.editText !== v)
            root.editText = v
    }

    onValueChanged: root.syncFromValue()
    Component.onCompleted: root.syncFromValue()

    contentItem: AppTextField {
        id: editor

        leftPadding: 12
        rightPadding: 30
        placeholderText: root.placeholderText
        text: root.editable ? root.editText : root.displayText
        enabled: root.editable
        autoScroll: root.editable
        readOnly: root.down
        selectByMouse: root.selectTextByMouse
        verticalAlignment: Text.AlignVCenter
        background: Item {}
        onTextEdited: root.valueEdited(text)
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.enabled ? Colors.colors.inputBg : Colors.colors.surface0
        border.width: 1
        border.color: (root.activeFocus || editor.activeFocus) ? Colors.colors.accent
                      : (root.hovered && root.enabled ? Colors.colors.borderStrong : Colors.colors.inputBorder)
    }

    indicator: Item {
        x: root.width - width - 6
        y: 0
        width: 24
        height: root.height

        IconImage {
            anchors.centerIn: parent
            name: "chevron-down"
            color: Colors.colors.textSecondary
            size: 16
        }

        // A real button: hand cursor, and clicking toggles the list even
        // though the control itself is an editor (Qt would otherwise show
        // an I-beam and the click's focus behavior is unclear).
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: root.popup.visible ? root.popup.close()
                                          : root.popup.open()
        }
    }

    delegate: ItemDelegate {
        id: itemDelegate
        width: ListView.view ? ListView.view.width : Math.max(0, root.width - 8)
        height: 28

        contentItem: Text {
            text: modelData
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

        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusSm
            border.width: 1
            border.color: Colors.colors.border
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
