import QtQuick
import QtQuick.Layouts
import Crescent 1.0
import ".."

ColumnLayout {
    Layout.fillWidth: true
    spacing: Colors.metrics.spacing12

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        AppTextField {
            id: quickHookCodeField
            Layout.fillWidth: true
            placeholderText: qsTranslate("ProfileHookCard", "Add H/R/E code live, e.g. HS4@401000 or HV@libpango-1.0.so!pango_layout_set_text")
            font.family: Colors.monoFamily
            onAccepted: {
                if (text.trim().length > 0) {
                    App.addHookCode(text)
                    text = ""
                }
            }
        }
        AppButton {
            text: qsTranslate("ProfileHookCard", "Add code")
            variant: "secondary"
            enabled: quickHookCodeField.text.trim().length > 0
            onClicked: {
                App.addHookCode(quickHookCodeField.text)
                quickHookCodeField.text = ""
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: App.hookAttached
        spacing: 8
        AppTextField {
            id: hookSearchField
            Layout.fillWidth: true
            placeholderText: qsTranslate("ProfileHookCard", "Search text visible on screen to find hooks…")
            onAccepted: App.searchHookText(text)
        }
        AppButton {
            text: qsTranslate("ProfileHookCard", "Find hooks")
            variant: "ghost"
            enabled: hookSearchField.text.trim().length > 0
            onClicked: App.searchHookText(hookSearchField.text)
        }
    }
    Repeater {
        model: App.hookSearchResults
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                text: String(modelData.hook_code || modelData.addr || "")
                color: Colors.colors.accent
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
            }
            Text {
                text: String(modelData.preview || "")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            AppButton {
                text: qsTranslate("ProfileHookCard", "Use")
                variant: "ghost"
                compact: true
                onClicked: App.addHookCode(String(modelData.hook_code || ""))
            }
        }
    }
}
