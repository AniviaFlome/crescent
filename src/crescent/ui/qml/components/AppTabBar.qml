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

                background: Rectangle {
                    color: tab.hovered && !tab.checked
                           ? Colors.colors.cardHover : "transparent"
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
