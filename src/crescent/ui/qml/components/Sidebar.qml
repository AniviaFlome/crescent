import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root
    property bool collapsed: false
    property int currentPage: 0
    signal pageSelected(int index)

    color: Colors.colors.sidebarBg

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 4

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.topMargin: 6
            Layout.bottomMargin: 10
            spacing: 10

            IconImage {
                name: "moon"
                color: Colors.colors.accent
                size: 20
            }
            Text {
                visible: !root.collapsed
                text: "Crescent"
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontTitle3
                font.weight: Font.DemiBold
            }
        }

        Repeater {
            model: [
                { icon: "activity", label: "Live" },
                { icon: "layers", label: "Profiles" },
                { icon: "history", label: "History" },
                { icon: "settings", label: "Settings" },
                { icon: "bug", label: "Diagnostics" }
            ]

            NavItem {
                Layout.fillWidth: true
                iconName: modelData.icon
                label: modelData.label
                collapsed: root.collapsed
                active: index === root.currentPage
                onClicked: root.pageSelected(index)
            }
        }

        Item { Layout.fillHeight: true }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: root.collapsed ? 40 : 76
            radius: Colors.metrics.radiusSm
            color: Colors.colors.cardBg
            border.width: 1
            border.color: Colors.colors.border

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 2

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    StatusDot { state: App.running ? "active" : "idle" }
                    Text {
                        visible: !root.collapsed
                        text: App.running ? "Running" : "Paused"
                        color: Colors.colors.textPrimary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        font.weight: Font.Medium
                    }
                }
                Text {
                    visible: !root.collapsed
                    text: App.captureBackend || "no capture"
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
                Text {
                    visible: !root.collapsed
                    text: App.lastProvider || "no provider"
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.pageSelected(4)
            }
        }
    }
}
