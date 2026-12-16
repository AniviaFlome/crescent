import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

TextArea {
    Layout.fillWidth: true
    implicitHeight: contentHeight + topPadding + bottomPadding
    Accessible.role: Accessible.EditableText
    Accessible.name: qsTranslate("HistoryPage", "History source line")
    Accessible.description: qsTranslate("HistoryPage", "Read-only original text")
    Accessible.focusable: true
    activeFocusOnTab: true
    readOnly: true
    selectByMouse: true
    padding: 0
    textFormat: TextEdit.PlainText
    color: Colors.colors.textSecondary
    selectionColor: Colors.colors.accent
    selectedTextColor: Colors.colors.onAccent
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontBody
    wrapMode: TextEdit.Wrap
    background: null
}
