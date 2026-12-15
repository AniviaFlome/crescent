import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root

    implicitHeight: Colors.metrics.tabBarHeight
    color: Colors.colors.base
    Layout.fillWidth: true
    Accessible.role: Accessible.PageTabList
    Accessible.name: qsTr("Main navigation")

    readonly property var tabs: [
        qsTr("Console"), qsTr("Profiles"), qsTr("History"),
        qsTr("Settings"), qsTr("Diagnostics")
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
                activeFocusOnTab: true
                checked: App.currentPage === index
                onClicked: App.setCurrentPage(index)
                Accessible.role: Accessible.PageTab
                Accessible.name: modelData
                Accessible.description: tab.checked ? qsTr("Current page") : (qsTr("Switch to ") + modelData)
                Accessible.checkable: true
                Accessible.checked: tab.checked
                Accessible.focusable: true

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
                Keys.onPressed: function(event) {
                    if (event.key === Qt.Key_Home) {
                        App.setCurrentPage(0)
                        tabRepeater.itemAt(0).forceActiveFocus(Qt.TabFocusReason)
                        event.accepted = true
                    } else if (event.key === Qt.Key_End) {
                        var last = root.tabs.length - 1
                        App.setCurrentPage(last)
                        tabRepeater.itemAt(last).forceActiveFocus(Qt.TabFocusReason)
                        event.accepted = true
                    }
                }

                function activate() {
                    tab.clicked()
                }
                Keys.onReturnPressed: function(event) {
                    tab.activate()
                    event.accepted = true
                }
                Keys.onEnterPressed: function(event) {
                    tab.activate()
                    event.accepted = true
                }

                background: Rectangle {
                    color: tab.hovered && !tab.checked
                           ? Colors.colors.cardHover : "transparent"
                    border.width: tab.visualFocus ? 2 : 0
                    border.color: Colors.colors.accent
                    radius: Colors.metrics.radiusSm
                }

                contentItem: Item {
                    Row {
                        id: tabRow
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5

                        Text {
                            id: tabLabel
                            text: tab.modelData
                            color: tab.checked ? Colors.colors.textPrimary
                                                : Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            font.weight: tab.checked ? Font.DemiBold : Font.Medium
                            font.letterSpacing: 0.2
                            renderType: Text.NativeRendering
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Rectangle {
                            visible: (tab.index === 1 && App.profileEditor.dirty)
                                     || (tab.index === 3 && App.settings.dirty)
                            width: 5
                            height: 5
                            radius: 2.5
                            color: Colors.colors.warning
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    Rectangle {
                        anchors.bottom: parent.bottom
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: tabRow.implicitWidth
                        height: 2
                        radius: 1
                        visible: tab.checked
                        color: Colors.colors.accent
                    }
                }
            }
        }

        Item { Layout.fillWidth: true }
    }
}
