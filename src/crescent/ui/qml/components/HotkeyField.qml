import QtQuick
import QtQuick.Controls
import Crescent 1.0

TextField {
    id: root
    property string sequence: ""
    signal captured(string sequence)

    implicitHeight: 36
    readOnly: true
    activeFocusOnPress: true
    placeholderText: "Press a key combination"
    text: root.sequence
    horizontalAlignment: Text.AlignHCenter
    color: Colors.colors.textPrimary
    placeholderTextColor: Colors.colors.textMuted
    selectionColor: Colors.colors.accent
    selectedTextColor: Colors.colors.onAccent
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    selectByMouse: true
    onSequenceChanged: root.captured(root.sequence)

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: Colors.colors.inputBg
        border.width: 1
        border.color: root.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
    }

    function keyName(key) {
        if (key === Qt.Key_Space) return "Space"
        if (key === Qt.Key_Tab) return "Tab"
        if (key === Qt.Key_Return) return "Return"
        if (key === Qt.Key_Enter) return "Enter"
        if (key === Qt.Key_Backspace) return "Backspace"
        if (key === Qt.Key_Delete) return "Delete"
        if (key === Qt.Key_Home) return "Home"
        if (key === Qt.Key_End) return "End"
        if (key === Qt.Key_PageUp) return "PageUp"
        if (key === Qt.Key_PageDown) return "PageDown"
        if (key === Qt.Key_Left) return "Left"
        if (key === Qt.Key_Right) return "Right"
        if (key === Qt.Key_Up) return "Up"
        if (key === Qt.Key_Down) return "Down"
        return ""
    }

    Keys.onPressed: function(event) {
        if (event.key === Qt.Key_Escape || event.key === Qt.Key_Backspace) {
            root.sequence = ""
            event.accepted = true
            return
        }

        var parts = []
        if (event.modifiers & Qt.ControlModifier) parts.push("Ctrl")
        if (event.modifiers & Qt.AltModifier) parts.push("Alt")
        if (event.modifiers & Qt.ShiftModifier) parts.push("Shift")
        if (event.modifiers & Qt.MetaModifier) parts.push("Super")

        var key = ""
        if (event.key >= Qt.Key_F1 && event.key <= Qt.Key_F35)
            key = "F" + (event.key - Qt.Key_F1 + 1)
        else if (event.text.length > 0 && event.text !== " ")
            key = event.text.toUpperCase()
        else
            key = root.keyName(event.key)

        if (key !== "") {
            parts.push(key)
            root.sequence = parts.join("+")
        }
        event.accepted = true
    }
}
