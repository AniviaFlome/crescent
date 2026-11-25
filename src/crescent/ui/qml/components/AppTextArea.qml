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
        border.width: 1
        border.color: root.activeFocus ? Colors.colors.accent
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
