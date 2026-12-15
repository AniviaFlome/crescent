import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

// Header language control: reads like the profile selector (28 px, input
// chrome) and opens the language popup instead of pretending to be a badge.
AbstractButton {
    id: root

    implicitWidth: Math.min(220, row.implicitWidth + 20)
    implicitHeight: 28
    leftPadding: 10
    rightPadding: 10
    topPadding: 0
    bottomPadding: 0
    hoverEnabled: true
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: qsTr("Change languages: ") + root.text
    Accessible.description: qsTr("Open the language selector")
    Accessible.focusable: true

    function activate() {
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

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.down ? Colors.colors.surface1
               : (root.hovered ? Colors.colors.cardHover : Colors.colors.inputBg)
        border.width: root.visualFocus ? 2 : 1
        border.color: (root.hovered || root.visualFocus || root.activeFocus)
                      ? Colors.colors.accent : Colors.colors.inputBorder
    }

    contentItem: RowLayout {
        id: row
        spacing: 6

        IconImage {
            name: "languages"
            color: Colors.colors.textSecondary
            size: 14
            Layout.alignment: Qt.AlignVCenter
        }
        Text {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: root.text
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontSmall
            font.weight: Font.DemiBold
            font.letterSpacing: 0.8
            elide: Text.ElideRight
            renderType: Text.NativeRendering
            Layout.alignment: Qt.AlignVCenter
        }
    }

    HoverHandler {
        cursorShape: Qt.PointingHandCursor
    }

    ToolTip.visible: root.hovered
    ToolTip.text: qsTr("Change languages (") + root.text + ")"
    ToolTip.delay: 500
}
