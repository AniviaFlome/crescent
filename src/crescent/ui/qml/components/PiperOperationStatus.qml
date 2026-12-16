import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    Layout.fillWidth: true
    spacing: Colors.metrics.spacing12

    Rectangle {
        visible: App.piperBusy
        Layout.fillWidth: true
        implicitHeight: 4
        radius: 2
        color: Colors.colors.surface0
        Rectangle {
            width: parent.width * Math.max(0, Math.min(1, App.piperProgress))
            height: parent.height
            radius: parent.radius
            color: Colors.colors.accent
        }
    }

    Text {
        visible: App.piperBusy && App.piperStage !== ""
        Layout.fillWidth: true
        text: App.piperStage
        textFormat: Text.PlainText
        color: Colors.colors.textSecondary
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        wrapMode: Text.Wrap
    }

    Text {
        objectName: "piperErrorText"
        visible: App.piperError !== ""
        Layout.fillWidth: true
        text: App.piperError
        textFormat: Text.PlainText
        color: Colors.colors.warning
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        wrapMode: Text.Wrap
    }
}
