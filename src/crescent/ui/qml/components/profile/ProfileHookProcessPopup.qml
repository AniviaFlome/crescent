import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import ".."

Popup {
    id: root
    property Item anchorItem: null
    signal processPicked(string value)

    parent: root.anchorItem
    x: 0
    y: root.anchorItem ? root.anchorItem.height + 6 : 0
    width: 400
    padding: 8
    modal: false
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    background: Rectangle {
        color: Colors.colors.mantle
        radius: Colors.metrics.radiusMd
        border.width: 1
        border.color: Colors.colors.border
    }

    contentItem: ColumnLayout {
        spacing: 6
        Text {
            text: App.hookProcesses.length > 0
                  ? (qsTranslate("ProfileHookCard", "Running processes: ") + App.hookProcesses.length + qsTranslate("ProfileHookCard", " — click to fill Game exe"))
                  : qsTranslate("ProfileHookCard", "No running processes found")
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            Layout.fillWidth: true
            wrapMode: Text.Wrap
        }
        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(240, contentHeight)
            visible: App.hookProcesses.length > 0
            clip: true
            model: App.hookProcesses
            ScrollBar.vertical: AppScrollBar {}
            delegate: ItemDelegate {
                width: ListView.view ? ListView.view.width : 0
                height: 32
                topPadding: 0
                bottomPadding: 0
                leftPadding: 8
                rightPadding: 8
                hoverEnabled: true
                contentItem: RowLayout {
                    spacing: 8
                    Text {
                        text: String(modelData.pid || "")
                        color: Colors.colors.textMuted
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontMicro
                        Layout.preferredWidth: 52
                    }
                    Text {
                        text: String(modelData.name || modelData)
                        color: Colors.colors.textPrimary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontSmall
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    Badge {
                        visible: !!(modelData.badge)
                        text: String(modelData.badge || "")
                        tone: (String(modelData.kind || "native") !== "native") ? "accent" : "muted"
                    }
                }
                background: Rectangle {
                    radius: 4
                    color: parent.hovered ? Colors.colors.cardHover : "transparent"
                }
                onClicked: {
                    var val = modelData.pid ? String(modelData.pid) : String(modelData.name || modelData)
                    root.processPicked(val)
                    root.close()
                }
            }
        }
    }
}
