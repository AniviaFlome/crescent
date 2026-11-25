import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root

    implicitHeight: Colors.metrics.tabBarHeight
    color: Colors.colors.base
    Layout.fillWidth: true

    readonly property var tabs: [
        "CONSOLE", "PROFILES", "HISTORY", "SETTINGS", "DIAGNOSTICS"
    ]

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Colors.colors.border
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        spacing: 4

        Repeater {
            id: tabRepeater
            model: root.tabs

            AbstractButton {
                id: tab
                required property int index
                required property string modelData

                objectName: "navigationPage" + index
                implicitWidth: tabLabel.implicitWidth + 24
                implicitHeight: Colors.metrics.tabBarHeight
                hoverEnabled: true
                checked: App.currentPage === index
                onClicked: App.setCurrentPage(index)
                Accessible.name: modelData

                Keys.onLeftPressed: {
                    var prev = (index + root.tabs.length - 1) % root.tabs.length
                    App.setCurrentPage(prev)
                    tabRepeater.itemAt(prev).forceActiveFocus(Qt.TabFocusReason)
                }
                Keys.onRightPressed: {
                    var next = (index + 1) % root.tabs.length
                    App.setCurrentPage(next)
                    tabRepeater.itemAt(next).forceActiveFocus(Qt.TabFocusReason)
                }

                background: Rectangle {
                    color: tab.hovered && !tab.checked
                           ? Colors.colors.cardHover : "transparent"
                    border.width: tab.visualFocus ? 1 : 0
                    border.color: Colors.colors.accent
                    radius: Colors.metrics.radiusSm
                }

                contentItem: Item {
                    Text {
                        id: tabLabel
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.verticalCenterOffset: 2
                        text: tab.modelData
                        color: tab.checked ? Colors.colors.textPrimary
                                            : Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontChip
                        font.weight: tab.checked ? Font.Bold : Font.Medium
                        font.letterSpacing: 1.3
                        renderType: Text.NativeRendering
                    }

                    Rectangle {
                        anchors.bottom: parent.bottom
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: tabLabel.implicitWidth
                        height: Colors.metrics.tabUnderlineHeight
                        visible: tab.checked
                        color: Colors.colors.accent
                    }
                }
            }
        }

        Item { Layout.fillWidth: true }
    }
}
