import QtQuick
import QtQuick.Layouts
import Crescent 1.0
import ".."

Flow {
    id: root

    property bool hasSelection: false
    property bool editingTranslation: false
    property string sourceText: ""
    property string translatedText: ""
    signal editRequested()

    Layout.fillWidth: true
    spacing: 6
    AppButton {
        text: qsTranslate("HistoryPage", "Copy translation")
        iconName: "copy"
        variant: "secondary"
        compact: true
        enabled: root.hasSelection
        onClicked: App.copyText(root.translatedText)
    }
    AppButton {
        text: qsTranslate("HistoryPage", "Copy source")
        iconName: "copy"
        variant: "ghost"
        compact: true
        enabled: root.hasSelection
        onClicked: App.copyText(root.sourceText)
    }
    AppButton {
        text: qsTranslate("HistoryPage", "Copy both")
        iconName: "copy"
        variant: "ghost"
        compact: true
        enabled: root.hasSelection
        onClicked: App.copyText((root.sourceText || "") + "\n" + (root.translatedText || ""))
    }
    AppButton {
        text: qsTranslate("HistoryPage", "Speak")
        iconName: "play"
        variant: "ghost"
        compact: true
        enabled: root.hasSelection
        onClicked: App.speakText(
            App.ttsTarget === "source"
            ? root.sourceText : root.translatedText)
    }
    AppButton {
        text: qsTranslate("HistoryPage", "Re-translate")
        iconName: "refresh-cw"
        variant: "ghost"
        compact: true
        enabled: root.hasSelection && !App.busy
        onClicked: App.retranslateText(root.sourceText)
    }
    AppButton {
        objectName: "historyEditTranslationButton"
        text: root.editingTranslation ? qsTranslate("HistoryPage", "Editing…") : qsTranslate("HistoryPage", "Edit translation")
        iconName: "settings"
        variant: "ghost"
        compact: true
        enabled: root.hasSelection && !root.editingTranslation
        onClicked: root.editRequested()
    }
}
