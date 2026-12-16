import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ItemDelegate {
    width: ListView.view ? ListView.view.width : 0
    height: 44
    leftPadding: 8
    rightPadding: 8
    hoverEnabled: true
    onClicked: App.selectHookThread(model.threadId, false)
    background: Rectangle {
        radius: 4
        color: model.selected ? Colors.colors.accentFaint
             : (parent.hovered ? Colors.colors.cardHover : "transparent")
        border.width: model.selected ? 1 : 0
        border.color: Colors.colors.accent
    }
    contentItem: ColumnLayout {
        spacing: 2
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            AbstractButton {
                implicitWidth: 18
                implicitHeight: 18
                onClicked: App.selectHookThread(model.threadId, true)
                ToolTip.visible: hovered
                ToolTip.text: qsTranslate("ProfileHookCard", "Toggle multi-thread selection")
                contentItem: Text {
                    text: model.selected ? "●" : "○"
                    color: model.selected ? Colors.colors.accent : Colors.colors.textMuted
                    font.family: Colors.monoFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
            Text {
                text: model.name
                color: model.selected ? Colors.colors.accent : Colors.colors.textPrimary
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
                font.weight: model.selected ? Font.Bold : Font.Medium
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            Text {
                text: model.hookCode || model.address
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
                elide: Text.ElideMiddle
                Layout.maximumWidth: 160
            }
            Text {
                text: "×" + model.count
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
            }
        }
        Text {
            text: model.preview || qsTranslate("ProfileHookCard", "No text yet")
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
    }
}
