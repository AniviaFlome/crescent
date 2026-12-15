import QtQuick
import QtQuick.Controls
import Crescent 1.0

TextField {
    id: root

    implicitHeight: 36
    leftPadding: 12
    rightPadding: 12
    hoverEnabled: true
    color: root.enabled ? Colors.colors.textPrimary : Colors.colors.textMuted
    placeholderTextColor: Colors.colors.textMuted
    selectionColor: Colors.colors.accent
    selectedTextColor: Colors.colors.onAccent
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    selectByMouse: true
    activeFocusOnTab: true
    Accessible.role: Accessible.EditableText
    Accessible.name: root.placeholderText !== "" ? root.placeholderText : qsTr("Text field")
    Accessible.description: root.readOnly ? qsTr("Read-only text field") : ""
    Accessible.focusable: true

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.enabled ? Colors.colors.inputBg : Colors.colors.surface0
        border.width: (root.activeFocus || root.visualFocus) ? 2 : 1
        border.color: (root.activeFocus || root.visualFocus) ? Colors.colors.accent
                      : (root.hovered && root.enabled ? Colors.colors.borderStrong : Colors.colors.inputBorder)
    }
}
