import QtQuick
import QtQuick.Controls
import Crescent 1.0

SpinBox {
    id: root

    // Unit drawn inside the field ("24 pt", "600 ms"), so every numeric row
    // ends on the same right edge instead of leaving a loose label outside.
    property string suffix: ""

    implicitHeight: 36
    implicitWidth: 140
    hoverEnabled: true
    activeFocusOnTab: true
    locale: Qt.locale("C")
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    Accessible.role: Accessible.SpinBox
    Accessible.name: root.suffix !== "" ? qsTr("Numeric value (") + root.suffix.trim() + ")"
                                        : qsTr("Numeric value")
    Accessible.description: qsTr("Use up and down arrow keys to adjust the value")
    Accessible.focusable: true
    // The displayed text may carry a unit suffix ("24 pt"), which the default
    // numeric validator would reject while editing.
    validator: null

    textFromValue: function(value, locale) {
        return root.suffix === "" ? String(value) : value + root.suffix
    }
    valueFromText: function(text, locale) {
        var digits = String(text).replace(/[^\d.-]/g, "")
        if (digits === "" || digits === "-" || digits === "." || digits === "-.")
            return root.value
        var parsed = Math.round(Number(digits))
        return isFinite(parsed) ? parsed : root.value
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.enabled ? Colors.colors.inputBg : Colors.colors.surface0
        border.width: (root.activeFocus || root.visualFocus) ? 2 : 1
        border.color: (root.activeFocus || root.visualFocus) ? Colors.colors.accent
                      : (root.hovered && root.enabled ? Colors.colors.borderStrong : Colors.colors.inputBorder)
    }

    contentItem: TextInput {
        id: spinInput
        text: root.displayText
        color: root.enabled ? Colors.colors.textPrimary : Colors.colors.textMuted
        selectionColor: Colors.colors.accent
        selectedTextColor: Colors.colors.onAccent
        font: root.font
        horizontalAlignment: Qt.AlignHCenter
        verticalAlignment: Qt.AlignVCenter
        readOnly: !root.editable || !root.enabled
        validator: root.validator
        inputMethodHints: Qt.ImhFormattedNumbersOnly
        // Keep the text clear of the steppers.
        anchors.left: root.down.indicator.right
        anchors.right: root.up.indicator.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: 2
        clip: true
        onEditingFinished: {
            if (!root.editable || !root.enabled)
                return
            var parsed = root.valueFromText(text, root.locale)
            if (isFinite(parsed)) {
                var clamped = Math.max(root.from, Math.min(root.to, parsed))
                if (clamped !== root.value) {
                    root.value = clamped
                    root.valueModified()
                }
            }
            text = Qt.binding(function() { return root.displayText })
        }
    }

    up.indicator: Rectangle {
        readonly property bool canStep: root.enabled && root.value < root.to
        implicitWidth: 32
        implicitHeight: 32
        x: parent.width - width - 2
        y: (parent.height - height) / 2
        radius: Colors.metrics.radiusSm
        color: !canStep ? "transparent"
               : (root.up.pressed ? Colors.colors.surface1
                  : (root.up.hovered ? Colors.colors.cardHover : "transparent"))
        border.width: 0
        Text {
            anchors.centerIn: parent
            text: "+"
            color: parent.canStep ? Colors.colors.textPrimary : Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: 16
            font.weight: Font.Medium
        }
    }

    down.indicator: Rectangle {
        readonly property bool canStep: root.enabled && root.value > root.from
        implicitWidth: 32
        implicitHeight: 32
        x: 2
        y: (parent.height - height) / 2
        radius: Colors.metrics.radiusSm
        color: !canStep ? "transparent"
               : (root.down.pressed ? Colors.colors.surface1
                  : (root.down.hovered ? Colors.colors.cardHover : "transparent"))
        border.width: 0
        Text {
            anchors.centerIn: parent
            text: "−"
            color: parent.canStep ? Colors.colors.textPrimary : Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: 16
            font.weight: Font.Medium
        }
    }
}
