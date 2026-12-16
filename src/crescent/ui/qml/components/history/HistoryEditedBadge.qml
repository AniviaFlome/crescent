import QtQuick
import QtQuick.Layouts
import Crescent 1.0
import ".."

RowLayout {
    Layout.fillWidth: true
    spacing: 6
    ChipLabel {
        objectName: "historyEditedBadge"
        text: qsTranslate("HistoryPage", "Edited override")
        tone: "accent"
    }
    Text {
        Layout.fillWidth: true
        text: qsTranslate("HistoryPage", "Stored in translation memory")
        color: Colors.colors.textMuted
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontMicro
    }
}
