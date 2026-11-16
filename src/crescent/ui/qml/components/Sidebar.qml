import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root
    property bool collapsed: false
    property int currentPage: 0
    signal pageSelected(int index)
    color: Colors.colors.sidebarBg

    Rectangle {
        anchors.right: parent.right
        height: parent.height
        width: 1
        color: Colors.colors.border
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.collapsed ? 8 : 16
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 12
            Layout.bottomMargin: 32
            spacing: 10
            IconImage {
                name: "moon"
                color: Colors.colors.accent
                size: 24
                Layout.alignment: Qt.AlignHCenter
            }
            ColumnLayout {
                visible: !root.collapsed
                spacing: 2
                Text {
                    text: "Crescent"
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: 20
                    font.weight: Font.DemiBold
                }
                Text {
                    text: "GAME TRANSLATOR"
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: 9
                    font.letterSpacing: 1.1
                }
            }
        }
        Text {
            visible: !root.collapsed
            Layout.leftMargin: 12
            Layout.bottomMargin: 8
            text: "WORKSPACE"
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: 10
            font.letterSpacing: 1.3
        }
        Repeater {
            model: [
                { icon: "languages", label: "Live translation" },
                { icon: "layers", label: "Game profiles" },
                { icon: "history", label: "History" }
            ]
            NavItem {
                objectName: "navigationPage" + index
                Layout.fillWidth: true
                iconName: modelData.icon
                label: modelData.label
                collapsed: root.collapsed
                active: index === root.currentPage
                onClicked: root.pageSelected(index)
            }
        }
        Item { Layout.fillHeight: true }
        Text {
            visible: !root.collapsed
            Layout.leftMargin: 12
            Layout.bottomMargin: 8
            text: "PREFERENCES"
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: 10
            font.letterSpacing: 1.3
        }
        NavItem {
            objectName: "navigationPage3"
            Layout.fillWidth: true
            iconName: "settings"
            label: "Settings"
            collapsed: root.collapsed
            active: root.currentPage === 3
            onClicked: root.pageSelected(3)
        }
        NavItem {
            objectName: "navigationPage4"
            Layout.fillWidth: true
            iconName: "activity"
            label: "Diagnostics"
            collapsed: root.collapsed
            active: root.currentPage === 4
            onClicked: root.pageSelected(4)
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 12
            implicitHeight: root.collapsed ? 40 : 64
            radius: Colors.metrics.radiusSm
            color: Colors.colors.cardBg
            RowLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8
                StatusDot {
                    state: App.busy || App.running ? "active" : "idle"
                    Layout.alignment: Qt.AlignHCenter
                }
                ColumnLayout {
                    visible: !root.collapsed
                    Layout.fillWidth: true
                    spacing: 3
                    Text {
                        text: App.busy ? "Reading dialogue" : (App.running ? "Auto capture on" : "Capture paused")
                        color: Colors.colors.textPrimary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontSmall
                    }
                    Text {
                        text: "F9 to " + (App.running ? "pause" : "resume")
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                    }
                }
            }
        }
    }
}
