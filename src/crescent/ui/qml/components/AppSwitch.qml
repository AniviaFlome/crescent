import QtQuick
import QtQuick.Controls
import Crescent 1.0

Switch {
    id: root

    implicitHeight: 28
    // The Basic style sizes the control from the content item only; the
    // absolutely positioned indicator contributes nothing. A label-less
    // switch therefore collapsed to zero width and hung off the row edge.
    implicitWidth: root.text !== ""
        ? root.implicitContentWidth + leftPadding + rightPadding
        : (root.indicator ? root.indicator.implicitWidth : 0)
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    hoverEnabled: true
    activeFocusOnTab: true
    opacity: root.enabled ? 1.0 : 0.45
    // QAccessible::Role has no Switch role before Qt 6.12; CheckBox is the
    // portable checkable role across stable Qt/Flatpak runtimes.
    Accessible.role: Accessible.CheckBox
    Accessible.name: root.text !== "" ? root.text : qsTr("Toggle")
    Accessible.checkable: true
    Accessible.checked: root.checked
    Accessible.focusable: true

    function activate() {
        if (!root.enabled)
            return
        root.checked = !root.checked
        root.toggled()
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

    // Label-less switches are used as bare toggles in SettingRow. The default
    // style still reserves a label box on the left, which pushed the pill
    // ~20 px left of the control column. Only reserve text space when a label
    // exists (the indicator itself sits at the control's left edge).
    padding: 0
    spacing: 0

    indicator: Rectangle {
        implicitWidth: 40
        implicitHeight: 22
        y: (root.height - height) / 2
        radius: 11
        color: root.checked ? Colors.colors.accent : Colors.colors.surface2

        Rectangle {
            anchors.fill: parent
            anchors.margins: -3
            radius: 14
            color: "transparent"
            border.width: 2
            border.color: Colors.colors.accent
            visible: root.visualFocus
        }

        Rectangle {
            x: root.checked ? parent.width - width - 2 : 2
            y: 2
            width: 18
            height: 18
            radius: 9
            color: root.checked ? Colors.colors.onAccent : Colors.colors.textSecondary

            Behavior on x {
                NumberAnimation {
                    duration: Colors.motionDuration(120)
                    easing.type: Easing.OutCubic
                }
            }
        }
        Behavior on color {
            ColorAnimation { duration: Colors.motionDuration(120) }
        }
    }

    contentItem: Text {
        text: root.text
        visible: root.text !== ""
        color: Colors.colors.textPrimary
        font: root.font
        // Clear the 40 px indicator only when there is a label to show.
        leftPadding: root.text !== "" ? root.indicator.width + 8 : 0
        verticalAlignment: Text.AlignVCenter
    }
}
