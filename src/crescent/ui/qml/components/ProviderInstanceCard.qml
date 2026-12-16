import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "Labels.js" as Labels

// Editor for one named provider instance. All edits write straight into the
// settings draft through App.setProviderField/setProviderKey/addProviderKey/
// removeProviderKey/setProviderOption;
// nothing is applied to the saved configuration until Save settings.
Rectangle {
    id: root
    objectName: "providerInstanceCard"

    property int rowIndex: 0
    property string instanceName: ""
    property string providerType: ""
    property bool instanceEnabled: true
    property string endpoint: ""
    property string modelName: ""
    property var keys: []
    property var options: ({})
    property string display: ""
    property string status: "not tested"
    property string detail: ""
    property bool revealKeys: false
    property var localKeys: []
    property string nameError: ""

    readonly property var keyRowsModel: {
        var rows = []
        var values = root.localKeys || []
        for (var i = 0; i < values.length; i++)
            rows.push({ "keyIndex": i, "value": values[i] })
        return rows
    }

    readonly property string typeKey: String(root.providerType || "").toLowerCase()
    readonly property bool isOllama: typeKey === "ollama"
                                    || typeKey === "ollama-generic"
                                    || typeKey === "ollama-milmmt"
                                    || typeKey === "milmmt"
                                    || typeKey === "ollama-translategemma"
                                    || typeKey === "translategemma"
                                    || typeKey.indexOf("ollama:") === 0
    readonly property bool isOpenAI: typeKey === "openai-compat"
                                     || typeKey.indexOf("llm:") === 0
                                     || typeKey.indexOf("openai-compat:") === 0
    readonly property bool isDeepL: typeKey === "deepl"
    readonly property bool isLibre: typeKey === "libre"
    readonly property bool isLingva: typeKey === "lingva"
    readonly property bool isMyMemory: typeKey === "mymemory"
    readonly property bool isArgos: typeKey === "argos"
    readonly property bool isPlugin: typeKey.indexOf("plugin:") === 0
    readonly property bool showEndpoint: isOllama || isOpenAI || isLibre || isLingva || isPlugin
    readonly property bool showModel: isOllama || isOpenAI || isPlugin
    readonly property bool showKeys: isDeepL || isOpenAI || isLibre || isPlugin
    readonly property bool showOllamaOptions: isOllama
    readonly property bool showOpenAIOptions: isOpenAI
    readonly property bool showMyMemoryOptions: isMyMemory
    readonly property bool testing: root.status === "checking"

    function optionText(key) {
        var opts = root.options || ({})
        var value = opts[key]
        if (value === undefined || value === null)
            return ""
        return String(value)
    }

    function syncText(field, value) {
        if (field && !field.activeFocus && field.text !== value)
            field.text = value
    }

    function restoreNameField() {
        if (nameField && nameField.text !== root.instanceName)
            nameField.text = root.instanceName
    }

    function validateNameField() {
        if (!nameField)
            return false
        var trimmed = nameField.text.trim()
        if (trimmed === root.instanceName) {
            root.nameError = ""
            return true
        }
        if (trimmed === "") {
            root.nameError = qsTr("Name cannot be empty")
            return false
        }
        if (!App.setProviderField(root.rowIndex, "name", trimmed)) {
            root.nameError = qsTr("Name already in use")
            return false
        }
        root.nameError = ""
        return true
    }

    function commitNameField() {
        if (!nameField)
            return false
        if (!root.validateNameField()) {
            root.restoreNameField()
            return false
        }
        if (nameField.text !== root.instanceName)
            nameField.text = root.instanceName
        return true
    }

    function syncOptionFields() {
        root.syncText(ollamaNumPredictField, root.optionText("num_predict"))
        root.syncText(openaiTemperatureField, root.optionText("temperature"))
        root.syncText(openaiMaxTokensField, root.optionText("max_tokens"))
        root.syncText(myMemoryEmailField, root.optionText("email"))
        root.syncText(argosSourceField, root.optionText("source_lang"))
    }

    function syncFromModel() {
        root.syncText(nameField, root.instanceName)
        root.syncText(endpointField, root.endpoint)
        root.syncText(modelField, root.modelName)
        var nextKeys = (root.keys || []).slice()
        if (JSON.stringify(root.localKeys || []) !== JSON.stringify(nextKeys))
            root.localKeys = nextKeys
        root.syncOptionFields()
    }

    // Use the scalar controller slots rather than passing a JS array through
    // setProviderKeys(row, QVariant): Qt 6.10's QML bridge drops JS-array
    // arguments to that slot, which left Add/Remove key as a no-op there.
    function addKey() {
        var next = (root.localKeys || []).slice()
        next.push("")
        root.localKeys = next
        App.addProviderKey(root.rowIndex)
    }

    function removeKeyAt(keyIdx) {
        var next = (root.localKeys || []).slice()
        next.splice(keyIdx, 1)
        root.localKeys = next
        App.removeProviderKey(root.rowIndex, keyIdx)
    }

    Layout.fillWidth: true
    implicitHeight: body.implicitHeight + 24
    radius: Colors.metrics.radiusSm + 2
    color: Colors.colors.surface0
    border.width: 1
    border.color: root.instanceEnabled ? Colors.colors.border : Colors.colors.divider

    Component.onCompleted: root.syncFromModel()

    Connections {
        target: App.providers
        function onChanged() { root.syncFromModel() }
    }
    Connections {
        target: App
        function onSettingsSaved() { root.revealKeys = false }
    }
    onInstanceNameChanged: {
        root.syncText(nameField, root.instanceName)
        if (nameField && nameField.text.trim() === root.instanceName)
            root.nameError = ""
    }
    onEndpointChanged: root.syncText(endpointField, root.endpoint)
    onModelNameChanged: root.syncText(modelField, root.modelName)
    onKeysChanged: {
        var nextKeys = (root.keys || []).slice()
        if (JSON.stringify(root.localKeys || []) !== JSON.stringify(nextKeys))
            root.localKeys = nextKeys
    }
    onOptionsChanged: root.syncOptionFields()

    ColumnLayout {
        id: body
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 12
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            StatusDot {
                state: root.status === "ok" ? "ok"
                     : root.status === "checking" ? "checking"
                     : root.status === "down" ? "down" : "idle"
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 1
                Text {
                    Layout.fillWidth: true
                    text: (root.rowIndex + 1) + ". " + (root.display || root.instanceName)
                    color: root.instanceEnabled ? Colors.colors.textPrimary : Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: Labels.option(root.providerType)
                          + (root.modelName ? " · " + root.modelName : "")
                    color: Colors.colors.textMuted
                    font.family: Colors.monoFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    elide: Text.ElideRight
                }
            }
            Badge {
                visible: !root.instanceEnabled
                text: qsTr("Disabled")
                tone: "muted"
            }
            AppSwitch {
                text: qsTr("Enabled")
                checked: root.instanceEnabled
                onToggled: App.setProviderEnabled(root.rowIndex, checked)
                Accessible.name: qsTr("Enable ") + root.instanceName
            }
            IconButton {
                iconName: "arrow-up"
                tooltip: qsTr("Move up")
                enabled: root.rowIndex > 0
                onClicked: App.moveProviderUp(root.rowIndex)
            }
            IconButton {
                iconName: "arrow-down"
                tooltip: qsTr("Move down")
                enabled: root.rowIndex < App.providers.count - 1
                onClicked: App.moveProviderDown(root.rowIndex)
            }
            IconButton {
                iconName: "trash-2"
                tooltip: qsTr("Remove provider")
                onClicked: App.removeProvider(root.rowIndex)
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            AppButton {
                text: root.testing ? qsTr("Testing…") : qsTr("Test")
                iconName: "zap"
                compact: true
                loading: root.testing
                enabled: !root.testing
                onClicked: App.testProvider(root.instanceName)
            }
            AppButton {
                visible: root.isOllama
                text: qsTr("Refresh models")
                iconName: "refresh-cw"
                variant: "ghost"
                compact: true
                onClicked: App.refreshOllamaModelsForRow(root.rowIndex)
            }
            Text {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                visible: root.detail !== ""
                text: root.detail
                textFormat: Text.PlainText
                color: root.status === "down" ? Colors.colors.warning
                                              : Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                elide: Text.ElideRight
            }
            Item {
                visible: root.detail === ""
                Layout.fillWidth: true
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 12
            rowSpacing: 8

            Text {
                text: qsTr("Name")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                Layout.preferredWidth: 110
            }
            AppTextField {
                id: nameField
                objectName: "providerNameField-" + root.rowIndex
                Layout.fillWidth: true
                placeholderText: qsTr("Unique instance name")
                onTextEdited: root.validateNameField()
                onEditingFinished: root.commitNameField()
            }

            Text {
                visible: root.nameError !== ""
                Layout.columnSpan: 2
                Layout.fillWidth: true
                text: root.nameError
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }

            Text {
                visible: root.showEndpoint
                text: root.isOpenAI ? qsTr("Endpoint") : qsTr("Host")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                Layout.preferredWidth: 110
            }
            AppTextField {
                id: endpointField
                visible: root.showEndpoint
                Layout.fillWidth: true
                placeholderText: root.isPlugin ? qsTr("Optional endpoint passed to the plugin")
                                               : (root.isOllama ? qsTr("http://127.0.0.1:11434")
                                               : (root.isLibre ? qsTr("http://127.0.0.1:5000")
                                                               : (root.isLingva ? qsTr("https://lingva.ml")
                                                                                : qsTr("https://api.openai.com/v1"))))
                onTextEdited: App.setProviderField(root.rowIndex, "endpoint", text)
            }

            Text {
                visible: root.showModel
                text: qsTr("Model")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                Layout.preferredWidth: 110
            }
            EditableComboBox {
                id: ollamaModelCombo
                visible: root.isOllama
                Layout.fillWidth: true
                placeholderText: qsTr("Pick or type a tag")
                model: App.ollamaModels
                value: root.modelName
                onValueEdited: function(text) {
                    App.setProviderField(root.rowIndex, "model", text)
                }
                onActivated: App.setProviderField(root.rowIndex, "model", model[currentIndex])
                onAccepted: App.setProviderField(root.rowIndex, "model", editText.trim())
            }
            AppTextField {
                id: modelField
                visible: root.isOpenAI || root.isPlugin
                Layout.fillWidth: true
                placeholderText: root.isPlugin ? qsTr("Optional model passed to the plugin") : qsTr("Model id")
                onTextEdited: App.setProviderField(root.rowIndex, "model", text)
            }

            Text {
                visible: root.showOllamaOptions
                text: qsTr("num_predict")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                Layout.preferredWidth: 110
            }
            AppTextField {
                id: ollamaNumPredictField
                visible: root.showOllamaOptions
                Layout.fillWidth: true
                placeholderText: "512"
                inputMethodHints: Qt.ImhDigitsOnly
                onTextEdited: {
                    if (!App.setProviderOption(root.rowIndex, "num_predict", text))
                        root.syncOptionFields()
                }
            }

            Text {
                visible: root.showOpenAIOptions
                text: qsTr("Temperature")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                Layout.preferredWidth: 110
            }
            AppTextField {
                id: openaiTemperatureField
                visible: root.showOpenAIOptions
                Layout.fillWidth: true
                placeholderText: "0.0"
                onTextEdited: {
                    if (!App.setProviderOption(root.rowIndex, "temperature", text))
                        root.syncOptionFields()
                }
            }

            Text {
                visible: root.showOpenAIOptions
                text: qsTr("Max tokens")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                Layout.preferredWidth: 110
            }
            AppTextField {
                id: openaiMaxTokensField
                visible: root.showOpenAIOptions
                Layout.fillWidth: true
                placeholderText: "1024"
                inputMethodHints: Qt.ImhDigitsOnly
                onTextEdited: {
                    if (!App.setProviderOption(root.rowIndex, "max_tokens", text))
                        root.syncOptionFields()
                }
            }

            Text {
                visible: root.showMyMemoryOptions
                text: qsTr("Email")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                Layout.preferredWidth: 110
            }
            AppTextField {
                id: myMemoryEmailField
                visible: root.showMyMemoryOptions
                Layout.fillWidth: true
                placeholderText: qsTr("Optional MyMemory email")
                onTextEdited: App.setProviderOption(root.rowIndex, "email", text)
            }

            Text {
                visible: root.isArgos
                text: qsTr("Default source")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                Layout.preferredWidth: 110
            }
            AppTextField {
                id: argosSourceField
                visible: root.isArgos
                Layout.fillWidth: true
                placeholderText: qsTr("Optional fallback when Auto (e.g. Japanese)")
                onTextEdited: {
                    if (!App.setProviderOption(root.rowIndex, "source_lang", text))
                        root.syncOptionFields()
                }
            }

            Text {
                visible: root.isArgos
                Layout.columnSpan: 2
                Layout.fillWidth: true
                text: qsTr("Offline pairs are downloaded on demand in the Argos Translate card below; language pairs are chosen per source/target at translate time.")
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: root.showKeys
            spacing: 6

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    text: root.isOpenAI ? qsTr("API keys (rotated in order)")
                                        : qsTr("API key")
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                }
                Badge {
                    text: root.localKeys.length + (root.localKeys.length === 1 ? qsTr(" key") : qsTr(" keys"))
                    tone: root.localKeys.length > 0 ? "accent" : "muted"
                }
                IconButton {
                    objectName: "providerRevealKeysButton-" + root.rowIndex
                    iconName: root.revealKeys ? "eye-off" : "eye"
                    tooltip: root.revealKeys ? qsTr("Hide keys") : qsTr("Show keys")
                    onClicked: root.revealKeys = !root.revealKeys
                }
                AppButton {
                    objectName: "providerAddKeyButton-" + root.rowIndex
                    text: qsTr("Add key")
                    iconName: "plus"
                    variant: "ghost"
                    compact: true
                    onClicked: root.addKey()
                }
            }

            Repeater {
                model: root.keyRowsModel
                RowLayout {
                    id: keyRow
                    required property var modelData
                    readonly property int keyIndex: modelData.keyIndex
                    Layout.fillWidth: true
                    spacing: 6
                    AppTextField {
                        objectName: "providerKeyField-" + root.rowIndex + "-" + keyRow.keyIndex
                        Layout.fillWidth: true
                        text: keyRow.modelData.value
                        echoMode: root.revealKeys ? TextInput.Normal : TextInput.Password
                        placeholderText: qsTr("API key")
                        onTextEdited: {
                            root.localKeys[keyRow.keyIndex] = text
                            App.setProviderKey(root.rowIndex, keyRow.keyIndex, text)
                        }
                    }
                    IconButton {
                        objectName: "providerRemoveKeyButton-" + root.rowIndex + "-" + keyRow.keyIndex
                        iconName: "trash-2"
                        tooltip: qsTr("Remove key")
                        onClicked: root.removeKeyAt(keyRow.keyIndex)
                    }
                }
            }
            Text {
                visible: root.localKeys.length === 0
                text: qsTr("No key configured")
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
            }
        }
    }
}
