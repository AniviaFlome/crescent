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

    // Minimalist tactile buttons: calm sentence case, soft radius, subtle borders.
    implicitHeight: compact ? 30 : 34
    leftPadding: compact ? 10 : 14
    rightPadding: compact ? 10 : 14
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontSmall
    font.weight: Font.Medium
    font.letterSpacing: 0.1
    hoverEnabled: true
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: text
    Accessible.focusable: true
    Accessible.description: root.enabled ? "" : (text + qsTr(" (disabled)"))

    function activate() {
        if (root.enabled)
            root.clicked()
    }

    Keys.onReturnPressed: function(event) {
        root.activate()
        event.accepted = true
    }
    Keys.onEnterPressed: function(event) {
        root.activate()
        event.accepted = true
    }

    readonly property color tint: {
        if (!root.enabled) return Colors.colors.textMuted
        if (variant === "primary") return Colors.colors.onAccent
        if (variant === "danger") return Colors.colors.onDanger
        if (variant === "ghostDanger")
            return (root.hovered || root.down) ? Colors.colors.danger : Colors.colors.textMuted
        return Colors.colors.textPrimary
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm + 2
        color: {
            if (!root.enabled)
                return (root.variant === "ghost" || root.variant === "ghostDanger")
                       ? "transparent" : Colors.colors.surface0
            if (root.variant === "primary")
                return root.down ? Colors.colors.accentPressed
                                 : (root.hovered ? Colors.colors.accentHover : Colors.colors.accent)
            if (root.variant === "danger")
                return root.down ? Colors.colors.dangerPressed
                                 : (root.hovered ? Colors.colors.dangerHover : Colors.colors.danger)
            if (root.variant === "ghostDanger")
                return root.down ? Colors.colors.dangerSoft
                                 : (root.hovered ? Colors.colors.dangerSoft : "transparent")
            if (root.variant === "ghost")
                return root.down ? Colors.colors.surface1
                                 : (root.hovered ? Colors.colors.cardHover : "transparent")
            return root.down ? Colors.colors.surface1
                             : (root.hovered ? Colors.colors.cardHover : Colors.colors.inputBg)
        }
        Behavior on color {
            ColorAnimation {
                duration: Colors.motionDuration(120)
                easing.type: Easing.OutCubic
            }
        }
        border.width: !root.enabled ? 0
                      : (root.visualFocus ? 2
                                          : ((root.variant === "primary" || root.variant === "ghost" || root.variant === "ghostDanger") ? 0 : 1))
        border.color: !root.enabled ? Colors.colors.border
                      : (root.visualFocus ? Colors.colors.accent
                                          : (root.hovered ? Colors.colors.borderStrong : Colors.colors.border))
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
