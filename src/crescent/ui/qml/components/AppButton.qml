import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Button {
    id: root
    property string variant: "secondary"
    property string iconName: ""
    property bool loading: false

    implicitHeight: 32
    leftPadding: 12
    rightPadding: 12
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    font.weight: Font.Medium
    hoverEnabled: true
    opacity: enabled ? 1 : 0.45
    Accessible.name: text

    readonly property color tint: {
        if (variant === "primary") return Colors.colors.onAccent
        if (variant === "danger") return Colors.colors.danger
        return Colors.colors.textPrimary
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: {
            if (root.variant === "primary")
                return root.down ? Colors.colors.accentPressed
                                 : (root.hovered ? Colors.colors.accentHover : Colors.colors.accent)
            if (root.variant === "ghost")
                return root.hovered ? Colors.colors.cardHover : "transparent"
            if (root.variant === "danger")
                return root.hovered ? Colors.colors.dangerSoft : "transparent"
            return root.hovered ? Colors.colors.cardHover : Colors.colors.inputBg
        }
        border.width: root.visualFocus ? 2 : ((root.variant === "primary" || root.variant === "ghost") ? 0 : 1)
        border.color: root.visualFocus ? Colors.colors.accent : Colors.colors.border
    }

    contentItem: RowLayout {

        spacing: 6

        IconImage {
            visible: root.iconName !== ""
            name: root.iconName
            color: root.tint
            size: 16
            Layout.alignment: Qt.AlignVCenter
        }
        Text {
            visible: root.text !== "" && !root.loading
            text: root.text
            color: root.tint
            font: root.font
            verticalAlignment: Text.AlignVCenter
            Layout.alignment: Qt.AlignVCenter
        }
        BusyIndicator {
            visible: root.loading
            running: root.loading
            implicitWidth: 16
            implicitHeight: 16
        }
    }
}
