import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import ".."

Rectangle {
    Layout.fillWidth: true
    Layout.preferredHeight: Math.min(220, Math.max(52, hookThreadsList.contentHeight + 8))
    color: Colors.colors.inputBg
    radius: Colors.metrics.radiusSm
    border.width: 1
    border.color: Colors.colors.border

    Text {
        anchors.centerIn: parent
        visible: App.hookThreads.count === 0
        text: qsTranslate("ProfileHookCard", "Waiting for dialogue text from game…")
        color: Colors.colors.textMuted
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
    }
    ListView {
        id: hookThreadsList
        anchors.fill: parent
        anchors.margins: 4
        clip: true
        model: App.hookThreads
        ScrollBar.vertical: AppScrollBar {}
        delegate: ProfileHookThreadDelegate {}
    }
}
