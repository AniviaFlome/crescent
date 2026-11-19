import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ItemDelegate {
    id: root
    property string iconName: ""
    property string label: ""
    property bool active: false
    property bool collapsed: false

    implicitHeight: 32
    Accessible.name: label
    ToolTip.visible: hovered && collapsed
    ToolTip.text: label
    ToolTip.delay: 400
    leftPadding: 12
    rightPadding: 10
    // ItemDelegate's 12px vertical padding leaves only 8px for a 14px
    // icon/label, which pushed both 3px below the row centre. Zero the
    // vertical padding so the content row can centre properly.
    topPadding: 0
    bottomPadding: 0
    hoverEnabled: true

    contentItem: RowLayout {
        spacing: 8

        IconImage {
            name: root.iconName
            color: root.active ? Colors.colors.accent : Colors.colors.textMuted
            size: 14
            Layout.preferredWidth: 14
            Layout.preferredHeight: 14
            Layout.alignment: root.collapsed ? Qt.AlignHCenter | Qt.AlignVCenter : Qt.AlignVCenter
        }
        Text {
            visible: !root.collapsed
            text: root.label.toUpperCase()
            color: root.active ? Colors.colors.textPrimary : Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontChip
            font.weight: root.active ? Font.Bold : Font.Medium
            font.letterSpacing: 1
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
        }
    }

    background: Rectangle {
        radius: Colors.metrics.radiusSm
        color: root.active ? Colors.colors.accentFaint
                             : (root.hovered ? Colors.colors.cardHover : "transparent")
        border.width: root.visualFocus ? 1 : 0
        border.color: Colors.colors.accent

        Rectangle {
            visible: root.active && !root.collapsed
            width: 3
            height: parent.height - 16
            radius: 1.5
            color: Colors.colors.accent
            anchors.left: parent.left
            anchors.leftMargin: 2
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
