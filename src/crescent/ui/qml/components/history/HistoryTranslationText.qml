import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

TextArea {
    objectName: "historyTranslationText"
    Layout.fillWidth: true
    implicitHeight: contentHeight + topPadding + bottomPadding
    Accessible.role: Accessible.EditableText
    Accessible.name: qsTranslate("HistoryPage", "History translation")
    Accessible.description: qsTranslate("HistoryPage", "Read-only translated text")
    Accessible.focusable: true
    activeFocusOnTab: true
    readOnly: true
    selectByMouse: true
    padding: 0
    textFormat: TextEdit.PlainText
    color: Colors.colors.textPrimary
    selectionColor: Colors.colors.accent
    selectedTextColor: Colors.colors.onAccent
    font.family: Colors.fontFamily
    font.pixelSize: Colors.metrics.fontTitle2
    font.weight: Font.Medium
    wrapMode: TextEdit.Wrap
    background: null
}
