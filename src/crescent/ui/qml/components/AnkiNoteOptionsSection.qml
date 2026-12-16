import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "Labels.js" as Labels

ColumnLayout {
    Layout.fillWidth: true
    spacing: Colors.metrics.spacing12

    SettingRow {
        resetKey: "anki_front_field"
        label: qsTranslate("GeneralSettings", "Front field")
        description: qsTranslate("GeneralSettings", "Field that receives the source line")
        SettingTextField {
            Layout.preferredWidth: 180
            configKey: "anki_front_field"
            trimmed: true
            Accessible.name: qsTranslate("GeneralSettings", "Anki front field")
        }
    }
    SettingRow {
        resetKey: "anki_back_field"
        label: qsTranslate("GeneralSettings", "Back field")
        description: qsTranslate("GeneralSettings", "Field that receives the translation")
        SettingTextField {
            Layout.preferredWidth: 180
            configKey: "anki_back_field"
            trimmed: true
            Accessible.name: qsTranslate("GeneralSettings", "Anki back field")
        }
    }
    SettingRow {
        resetKey: "anki_tags"
        label: qsTranslate("GeneralSettings", "Tags")
        description: qsTranslate("GeneralSettings", "Comma-separated tags applied to new notes")
        AppTextField {
            id: ankiTagsField
            Layout.preferredWidth: 220
            placeholderText: qsTranslate("GeneralSettings", "crescent, game")
            Accessible.name: qsTranslate("GeneralSettings", "Anki tags")
            function syncTags() {
                if (activeFocus)
                    return
                var raw = App.settings.values.anki_tags || []
                var next = raw instanceof Array ? raw.join(", ") : String(raw)
                if (text !== next)
                    text = next
            }
            Component.onCompleted: syncTags()
            Connections {
                target: App.settings
                function onValuesChanged() { ankiTagsField.syncTags() }
            }
            onTextEdited: {
                var parts = text.split(",")
                var tags = []
                for (var i = 0; i < parts.length; i++) {
                    var clean = String(parts[i]).trim()
                    if (clean !== "" && tags.indexOf(clean) < 0)
                        tags.push(clean)
                }
                App.settings.setValue("anki_tags", tags)
            }
        }
    }
    SettingRow {
        resetKey: "anki_context_enabled"
        label: qsTranslate("GeneralSettings", "Include context")
        description: qsTranslate("GeneralSettings", "Add surrounding lines and/or the source sentence to an extra field")
        SettingSwitch {
            configKey: "anki_context_enabled"
            Accessible.name: qsTranslate("GeneralSettings", "Include context")
        }
    }
    SettingRow {
        visible: Boolean(App.settings.values.anki_context_enabled)
        resetKey: "anki_context_content"
        label: qsTranslate("GeneralSettings", "Context content")
        description: qsTranslate("GeneralSettings", "What the extra field receives")
        SettingComboBox {
            Layout.preferredWidth: 180
            configKey: "anki_context_content"
            model: ["both", "context", "sentence"]
            displayFor: function(name) { return Labels.option(name) }
            Accessible.name: qsTranslate("GeneralSettings", "Context content")
        }
    }
    SettingRow {
        visible: Boolean(App.settings.values.anki_context_enabled)
        resetKey: "anki_context_field"
        label: qsTranslate("GeneralSettings", "Context field")
        description: qsTranslate("GeneralSettings", "Note type field that receives the context")
        SettingTextField {
            Layout.preferredWidth: 180
            configKey: "anki_context_field"
            trimmed: true
            Accessible.name: qsTranslate("GeneralSettings", "Anki context field")
        }
    }
    SettingRow {
        resetKey: "anki_duplicate_policy"
        label: qsTranslate("GeneralSettings", "Duplicates")
        description: qsTranslate("GeneralSettings", "Prevent matches existing notes in the deck; Allow lets Anki create duplicates")
        SettingComboBox {
            Layout.preferredWidth: 190
            configKey: "anki_duplicate_policy"
            model: ["prevent", "allow"]
            displayFor: function(name) { return Labels.option(name) }
            Accessible.name: qsTranslate("GeneralSettings", "Duplicate policy")
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        AppButton {
            objectName: "ankiTestButton"
            text: App.ankiTestBusy
                  ? qsTranslate("GeneralSettings", "Testing…")
                  : qsTranslate("GeneralSettings", "Test connection & note type")
            iconName: "refresh-cw"
            loading: App.ankiTestBusy
            enabled: !App.ankiTestBusy
            onClicked: App.testAnkiConnection()
        }
        Item { Layout.fillWidth: true }
    }
    Text {
        objectName: "ankiTestStatusText"
        visible: App.ankiTestStatus !== ""
        Layout.fillWidth: true
        text: App.ankiTestStatus
        textFormat: Text.PlainText
        color: App.ankiTestOk ? Colors.colors.success : Colors.colors.warning
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        wrapMode: Text.Wrap
    }
}
