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
        { icon: "languages", label: "CONSOLE" },
        { icon: "layers", label: "PROFILES" },
        { icon: "history", label: "HISTORY" },
        { icon: "settings", label: "SETTINGS" },
        { icon: "bug", label: "DIAGNOSTICS" }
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
                required property var modelData

                objectName: "navigationPage" + index
                implicitWidth: content.implicitWidth + 20
                implicitHeight: Colors.metrics.tabBarHeight
                hoverEnabled: true
                checked: App.currentPage === index
                onClicked: App.setCurrentPage(index)
                Accessible.name: modelData.label

                background: Rectangle {
                    color: tab.hovered && !tab.checked ? Colors.colors.cardHover : "transparent"
                }

                contentItem: Item {
                    id: content

                    implicitWidth: row.implicitWidth

                    RowLayout {
                        id: row
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.top: parent.top
                        anchors.topMargin: 10
                        spacing: 6

                        IconImage {
                            name: tab.modelData.icon
                            size: 12
                            color: tab.checked ? Colors.colors.accent : Colors.colors.textMuted
                        }
                        Text {
                            text: tab.modelData.label
                            color: tab.checked ? Colors.colors.textPrimary : Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontChip
                            font.weight: tab.checked ? Font.Bold : Font.Medium
                            font.letterSpacing: 1.2
                        }
                    }

                    Rectangle {
                        anchors.bottom: parent.bottom
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: parent.width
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
