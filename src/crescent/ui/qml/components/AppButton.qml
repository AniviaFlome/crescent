import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Button {
    id: root
    property string variant: "secondary"
    property string iconName: ""
    property bool loading: false
    property bool compact: false
    property int iconSize: compact ? 14 : 16

    // Reference spec: chunky rectangular key-like buttons, uppercase
    // letterspaced labels, 1px border, 4px radius.
    implicitHeight: compact ? 32 : 38
    leftPadding: compact ? 12 : 16
    rightPadding: compact ? 12 : 16
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontCaption
    font.weight: Font.DemiBold
    font.capitalization: Font.AllUppercase
    font.letterSpacing: 0.6
    hoverEnabled: true
    Accessible.name: text

    readonly property color tint: {
        if (!root.enabled) return Colors.colors.textMuted
        if (variant === "primary") return Colors.colors.onAccent
        if (variant === "danger") return Colors.colors.onDanger
        return Colors.colors.textPrimary
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: {
            if (!root.enabled)
                return root.variant === "ghost" ? "transparent" : Colors.colors.surface0
            if (root.variant === "primary")
                return root.down ? Colors.colors.accentPressed
                                 : (root.hovered ? Colors.colors.accentHover : Colors.colors.accent)
            if (root.variant === "danger")
                return root.down ? Colors.colors.dangerPressed
                                 : (root.hovered ? Colors.colors.dangerHover : Colors.colors.danger)
            if (root.variant === "ghost")
                return root.down ? Colors.colors.surface1
                                 : (root.hovered ? Colors.colors.cardHover : "transparent")
            return root.down ? Colors.colors.surface1
                             : (root.hovered ? Colors.colors.cardHover : Colors.colors.inputBg)
        }
        Behavior on color {
            ColorAnimation { duration: 120; easing.type: Easing.OutCubic }
        }
        border.width: !root.enabled ? 0
                      : (root.visualFocus ? 2
                                          : ((root.variant === "primary" || root.variant === "ghost") ? 0 : 1))
        border.color: !root.enabled ? Colors.colors.border
                      : (root.visualFocus ? Colors.colors.accent : Colors.colors.borderStrong)
    }

    contentItem: RowLayout {

        spacing: 8

        IconImage {
            visible: root.iconName !== "" && !root.loading
            name: root.iconName
            color: root.tint
            size: root.iconSize
            Layout.alignment: Qt.AlignVCenter
        }
        Text {
            visible: root.text !== "" && !root.loading
            text: root.text
            color: root.tint
            font: root.font
            renderType: Text.NativeRendering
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
