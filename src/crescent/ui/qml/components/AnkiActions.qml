import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    id: root
    objectName: "ankiActions"

    property string front: ""
    property string back: ""
    property bool compact: true
    property string addButtonName: "ankiAddButton"
    property string testButtonName: "ankiTestButton"
    property string sendStatusName: "ankiSendStatusText"
    property string testStatusName: "ankiTestStatusText"
    property string contextSwitchName: "ankiContextSwitch"
    property string contextModeName: "ankiContextModeCombo"

    readonly property bool canSend: String(root.front || "").trim() !== ""
                                  && String(root.back || "").trim() !== ""
    readonly property var contextModes: ["both", "context", "sentence"]

    spacing: 6

    function syncContext() {
        var enabled = !!App.settings.values.anki_context_enabled
        if (contextSwitch.checked !== enabled)
            contextSwitch.checked = enabled
        var mode = String(App.settings.values.anki_context_content || "both")
        var idx = Math.max(0, root.contextModes.indexOf(mode))
        if (contextModeCombo.currentIndex !== idx)
            contextModeCombo.currentIndex = idx
    }

    Component.onCompleted: root.syncContext()

    Connections {
        target: App.settings
        function onValuesChanged() { root.syncContext() }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6

        AppButton {
            objectName: root.addButtonName
            text: App.ankiSendBusy ? qsTr("Sending…") : qsTr("Add to Anki")
            iconName: "upload"
            variant: "secondary"
            compact: root.compact
            loading: App.ankiSendBusy
            enabled: root.canSend && !App.ankiSendBusy
            onClicked: App.sendLineToAnki(root.front, root.back)
            Accessible.name: qsTr("Add to Anki")
        }
        AppButton {
            objectName: root.testButtonName
            text: App.ankiTestBusy ? qsTr("Testing…") : qsTr("Test Anki")
            iconName: "zap"
            variant: "ghost"
            compact: root.compact
            loading: App.ankiTestBusy
            enabled: !App.ankiTestBusy
            onClicked: App.testAnkiConnection()
            Accessible.name: qsTr("Test Anki connection and note type")
        }
        AppSwitch {
            id: contextSwitch
            objectName: root.contextSwitchName
            text: qsTr("Context")
            checked: !!App.settings.values.anki_context_enabled
            onToggled: App.settings.setValue("anki_context_enabled", checked)
            Accessible.name: qsTr("Include Anki context")
        }
        AppComboBox {
            id: contextModeCombo
            objectName: root.contextModeName
            Layout.preferredWidth: 130
            implicitHeight: 30
            visible: Boolean(App.settings.values.anki_context_enabled)
            model: root.contextModes
            displayFor: function(name) {
                if (name === "context") return qsTr("Context lines")
                if (name === "sentence") return qsTr("Sentence")
                return qsTr("Context + sentence")
            }
            onActivated: App.settings.setValue("anki_context_content", model[currentIndex])
            Accessible.name: qsTr("Anki context content")
        }
        Item { Layout.fillWidth: true }
    }

    Text {
        objectName: root.sendStatusName
        Layout.fillWidth: true
        visible: App.ankiSendStatus !== ""
        text: App.ankiSendStatus
        textFormat: Text.PlainText
        color: App.ankiSendBusy ? Colors.colors.textSecondary
               : (App.ankiSendOk ? Colors.colors.success : Colors.colors.warning)
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        wrapMode: Text.Wrap
    }

    Text {
        objectName: root.testStatusName
        Layout.fillWidth: true
        visible: App.ankiTestStatus !== ""
        text: App.ankiTestStatus
        textFormat: Text.PlainText
        color: App.ankiTestBusy ? Colors.colors.textSecondary
               : (App.ankiTestOk ? Colors.colors.success : Colors.colors.warning)
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        wrapMode: Text.Wrap
    }
}
