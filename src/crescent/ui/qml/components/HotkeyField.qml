import QtQuick
import QtQuick.Controls
import Crescent 1.0

TextField {
    id: root
    property string sequence: ""
    property string label: ""
    signal captured(string sequence)

    implicitHeight: 36
    readOnly: true
    activeFocusOnPress: true
    activeFocusOnTab: true
    Accessible.role: Accessible.HotkeyField
    Accessible.name: (label !== "" ? label : qsTr("Shortcut"))
                     + (sequence !== "" ? ": " + sequence : qsTr(", not set"))
    Accessible.description: qsTr("Press a key combination to bind it; Escape clears it; Tab moves to the next field")
    Accessible.focusable: true
    placeholderText: qsTr("Press a key combination")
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
    onActiveFocusChanged: App.setHotkeyCaptureActive(root.activeFocus)
    Component.onDestruction: {
        if (root.activeFocus)
            App.setHotkeyCaptureActive(false)
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: Colors.colors.inputBg
        border.width: (root.activeFocus || root.visualFocus) ? 2 : 1
        border.color: (root.activeFocus || root.visualFocus) ? Colors.colors.accent : Colors.colors.inputBorder
    }

    function keyName(key) {
        if (key >= Qt.Key_A && key <= Qt.Key_Z)
            return String.fromCharCode(65 + (key - Qt.Key_A))
        if (key >= Qt.Key_0 && key <= Qt.Key_9)
            return String.fromCharCode(48 + (key - Qt.Key_0))
        if (key >= Qt.Key_F1 && key <= Qt.Key_F35)
            return "F" + (key - Qt.Key_F1 + 1)
        if (key === Qt.Key_Space) return "Space"
        if (key === Qt.Key_Return) return "Return"
        if (key === Qt.Key_Enter) return "Enter"
        if (key === Qt.Key_Delete) return "Delete"
        if (key === Qt.Key_Insert) return "Insert"
        if (key === Qt.Key_Pause) return "Pause"
        if (key === Qt.Key_Print) return "Print"
        if (key === Qt.Key_Home) return "Home"
        if (key === Qt.Key_End) return "End"
        if (key === Qt.Key_PageUp) return "PageUp"
        if (key === Qt.Key_PageDown) return "PageDown"
        if (key === Qt.Key_Left) return "Left"
        if (key === Qt.Key_Right) return "Right"
        if (key === Qt.Key_Up) return "Up"
        if (key === Qt.Key_Down) return "Down"
        if (key === Qt.Key_Minus) return "-"
        if (key === Qt.Key_Equal) return "="
        if (key === Qt.Key_BracketLeft) return "["
        if (key === Qt.Key_BracketRight) return "]"
        if (key === Qt.Key_Backslash) return "\\"
        if (key === Qt.Key_Semicolon) return ";"
        if (key === Qt.Key_Apostrophe) return "'"
        if (key === Qt.Key_Comma) return ","
        if (key === Qt.Key_Period) return "."
        if (key === Qt.Key_Slash) return "/"
        if (key === Qt.Key_QuoteLeft) return "`"
        return ""
    }

    Keys.onPressed: function(event) {
        if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) {
            event.accepted = false
            return
        }
        if (event.key === Qt.Key_Escape || event.key === Qt.Key_Backspace) {
            root.sequence = ""
            event.accepted = true
            return
        }
        // Ignore bare modifier presses until a non-modifier key completes the combo.
        if (event.key === Qt.Key_Control || event.key === Qt.Key_Shift
                || event.key === Qt.Key_Alt || event.key === Qt.Key_Meta
                || event.key === Qt.Key_Super_L || event.key === Qt.Key_Super_R) {
            event.accepted = true
            return
        }

        var parts = []
        if (event.modifiers & Qt.ControlModifier) parts.push("Ctrl")
        if (event.modifiers & Qt.AltModifier) parts.push("Alt")
        if (event.modifiers & Qt.ShiftModifier) parts.push("Shift")
        if (event.modifiers & Qt.MetaModifier) parts.push("Meta")

        var key = root.keyName(event.key)
        if (key === "" && event.text.length === 1) {
            var code = event.text.charCodeAt(0)
            if (code >= 33 && code <= 126)
                key = event.text.toUpperCase()
        }

        if (key !== "") {
            parts.push(key)
            root.sequence = parts.join("+")
        }
        event.accepted = true
    }
}
