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
            implicitHeight: 40
            radius: Colors.metrics.radiusSm
            color: root.collapsed ? "transparent" : Colors.colors.cardBg
            border.width: root.collapsed ? 0 : 1
            border.color: Colors.colors.border

            RowLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 6
                Layout.alignment: Qt.AlignVCenter

                StatusDot {
                    state: App.running ? "active" : "idle"
                    Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
                }
                Text {
                    visible: !root.collapsed
                    text: App.running ? "On" : "Off"
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    font.weight: Font.Medium
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                    elide: Text.ElideRight
                }
            }
        }
    }
}
