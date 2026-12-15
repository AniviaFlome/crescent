import QtQuick
import QtQuick.Controls
import Crescent 1.0

// Reusable multiline TextArea that advances keyboard focus on Tab/Backtab
// instead of trapping focus by inserting literal tabs, and supports external
// sync without breaking bindings on user edits.
TextArea {
    id: root

    wrapMode: TextArea.Wrap
    selectByMouse: true
    color: root.enabled ? Colors.colors.textPrimary : Colors.colors.textMuted
    placeholderTextColor: Colors.colors.textMuted
    selectionColor: Colors.colors.accent
    selectedTextColor: Colors.colors.onAccent
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    padding: 10
    hoverEnabled: true
    activeFocusOnTab: true
    Accessible.role: Accessible.EditableText
    Accessible.name: root.placeholderText !== "" ? root.placeholderText : qsTr("Text area")
    Accessible.description: root.readOnly ? qsTr("Read-only text") : qsTr("Multiline text input; Tab moves to the next field")
    Accessible.focusable: true

    function syncText(value, force) {
        var next = (value === undefined || value === null) ? "" : String(value)
        if (!force && root.activeFocus)
            return
        if (root.text !== next)
            root.text = next
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.enabled ? Colors.colors.inputBg : Colors.colors.surface0
        border.width: (root.activeFocus || root.visualFocus) ? 2 : 1
        border.color: (root.activeFocus || root.visualFocus) ? Colors.colors.accent
                      : (root.hovered && root.enabled ? Colors.colors.borderStrong : Colors.colors.inputBorder)
    }

    Keys.onTabPressed: function(event) {
        var next = root.nextItemInFocusChain(true)
        if (next)
            next.forceActiveFocus(Qt.TabFocusReason)
        event.accepted = true
    }
    Keys.onBacktabPressed: function(event) {
        var prev = root.nextItemInFocusChain(false)
        if (prev)
            prev.forceActiveFocus(Qt.BacktabFocusReason)
        event.accepted = true
    }
}
