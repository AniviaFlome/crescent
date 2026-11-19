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
    locale: Qt.locale("C")
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    // The displayed text may carry a unit suffix ("24 pt"), which the default
    // numeric validator would reject while editing.
    validator: null

    textFromValue: function(value, locale) {
        return root.suffix === "" ? String(value) : value + root.suffix
    }
    valueFromText: function(text, locale) {
        var digits = String(text).replace(/[^\d.-]/g, "")
        return digits === "" ? root.value : Math.round(Number(digits))
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: Colors.colors.inputBg
        border.width: 1
        border.color: root.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
    }

    contentItem: TextInput {
        text: root.displayText
        color: Colors.colors.textPrimary
        selectionColor: Colors.colors.accent
        selectedTextColor: Colors.colors.onAccent
        font: root.font
        horizontalAlignment: Qt.AlignHCenter
        verticalAlignment: Qt.AlignVCenter
        readOnly: !root.editable
        validator: root.validator
        inputMethodHints: Qt.ImhDigitsOnly
        // Keep the text clear of the steppers.
        anchors.left: root.down.indicator.right
        anchors.right: root.up.indicator.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: 2
        clip: true
        onEditingFinished: {
            if (root.editable)
                root.valueFromText(text, root.locale)
        }
    }

    up.indicator: Rectangle {
        implicitWidth: 32
        implicitHeight: 32
        x: parent.width - width - 2
        y: (parent.height - height) / 2
        radius: Colors.metrics.radiusSm
        color: root.up.hovered ? Colors.colors.cardHover : "transparent"
        border.width: 0
        Text {
            anchors.centerIn: parent
            text: "+"
            color: root.enabled ? Colors.colors.textPrimary : Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: 16
            font.weight: Font.Medium
        }
    }

    down.indicator: Rectangle {
        implicitWidth: 32
        implicitHeight: 32
        x: 2
        y: (parent.height - height) / 2
        radius: Colors.metrics.radiusSm
        color: root.down.hovered ? Colors.colors.cardHover : "transparent"
        border.width: 0
        Text {
            anchors.centerIn: parent
            text: "−"
            color: root.enabled ? Colors.colors.textPrimary : Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: 16
            font.weight: Font.Medium
        }
    }
}
