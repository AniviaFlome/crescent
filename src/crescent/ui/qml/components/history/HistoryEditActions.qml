import QtQuick
import QtQuick.Layouts
import Crescent 1.0
import ".."

RowLayout {
    Layout.fillWidth: true
    spacing: 6
    signal saveRequested()
    signal cancelRequested()

    AppButton {
        objectName: "historySaveOverrideButton"
        text: qsTranslate("HistoryPage", "Save override")
        iconName: "check"
        variant: "primary"
        compact: true
        onClicked: saveRequested()
    }
    AppButton {
        objectName: "historyCancelOverrideButton"
        text: qsTranslate("HistoryPage", "Cancel")
        variant: "ghost"
        compact: true
        onClicked: cancelRequested()
    }
    Text {
        Layout.fillWidth: true
        text: qsTranslate("HistoryPage", "Saves a translation memory override for this source line.")
        color: Colors.colors.textMuted
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontMicro
        wrapMode: Text.Wrap
    }
}
