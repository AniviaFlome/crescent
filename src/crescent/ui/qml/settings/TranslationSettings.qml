import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

AppScrollView {
    id: root
    clip: true
    rightPadding: Colors.metrics.spacing16
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: AppScrollBar {}

    function formatBytes(value) {
        var n = Number(value || 0)
        if (n < 1024)
            return Math.round(n) + " B"
        if (n < 1024 * 1024)
            return (n / 1024).toFixed(1) + " KB"
        return (n / (1024 * 1024)).toFixed(1) + " MB"
    }

    function cacheSummary() {
        var s = App.cacheStats || ({})
        if (s.status === "disabled")
            return qsTr("Cache disabled — enable it and save to start collecting entries")
        if (s.status === "unavailable" || s.status === "error")
            return qsTr("Cache unavailable") + (s.error ? " — " + s.error : "")
        var diskEntries = (s.disk_entries === null || s.disk_entries === undefined)
                          ? "—" : String(s.disk_entries)
        return qsTr("Memory ") + (s.memory_entries || 0) + "/" + (s.memory_limit || 0)
               + qsTr(" entries · Disk ") + diskEntries + qsTr(" entries · ")
               + root.formatBytes(s.disk_bytes || 0)
               + " · " + (s.hits || 0) + qsTr(" hits / ") + (s.misses || 0) + qsTr(" misses")
    }

    function argosStatusLabel() {
        if (App.argosBusy)
            return App.argosOperation === "remove" ? qsTr("Removing…")
                   : (App.argosOperation === "install" ? qsTr("Installing…") : qsTr("Working…"))
        if (!App.argosAvailable)
            return qsTr("Not installed")
        if (App.argosStatus === "error")
            return qsTr("Error")
        return qsTr("Available")
    }

    function argosStatusTone() {
        if (App.argosBusy)
            return "accent"
        if (!App.argosAvailable || App.argosStatus === "error")
            return "warning"
        return "success"
    }

    function submitAddProvider() {
        if (addProviderCombo.currentIndex < 0
                || addProviderCombo.currentIndex >= addProviderCombo.model.length)
            return
        var providerType = addProviderCombo.model[addProviderCombo.currentIndex]
        var created = App.addProviderInstance(providerType, addProviderNameField.text)
        if (created !== "")
            addProviderNameField.text = ""
    }

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: qsTr("In-Place (In-Game) Display")
            subtitle: qsTr("Render translations directly over game text, matching font, color, and background")

            SettingRow {
                resetKey: "overlay_anchor"
                label: qsTr("Enable in-place mode")
                description: qsTr("Replaces original sentences in-game instead of showing a subtitle bar")
                AppSwitch {
                    checked: App.settings.values.overlay_anchor === "inplace"
                    onToggled: App.settings.setValue("overlay_anchor", checked ? "inplace" : "above")
                    Accessible.name: qsTr("Enable in-place mode")
                }
            }

            SettingRow {
                label: qsTr("In-place blending & font matching")
                description: qsTr("Configure smart inpaint, font archetype matching, and HUD noise filtering")
                AppButton {
                    text: qsTr("Open Overlay settings…")
                    variant: "ghost"
                    onClicked: App.setSettingsPage(4)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Provider chain")
            subtitle: qsTr("Draft order — tried in order, first success wins. Save settings to apply.")

            Repeater {
                model: App.providers
                ProviderInstanceCard {
                    Layout.fillWidth: true
                    rowIndex: index
                    instanceName: model.name
                    providerType: model.providerType
                    instanceEnabled: model.enabled
                    endpoint: model.endpoint
                    modelName: model.modelName
                    keys: model.keys || []
                    options: model.options || ({})
                    display: model.display
                    status: model.status
                    detail: model.detail
                }
            }

            Text {
                visible: App.providers.count === 0
                Layout.fillWidth: true
                text: qsTr("No provider instances configured. Add one below before saving.")
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
            }

            Flow {
                Layout.fillWidth: true
                spacing: 8

                AppComboBox {
                    id: addProviderCombo
                    width: Math.min(220, parent.width)
                    Accessible.name: qsTr("Provider type")
                    Accessible.description: qsTr("Choose the translation provider type to add")
                    model: {
                        var base = [
                            "google", "bing", "mymemory", "lingva", "libre",
                            "deepl", "ollama", "openai-compat", "argos"
                        ]
                        var pluginTypes = []
                        var plugins = App.plugins || []
                        for (var i = 0; i < plugins.length; i++) {
                            var plugin = plugins[i]
                            if (!plugin || !plugin.enabled)
                                continue
                            var providers = plugin.providers || []
                            for (var j = 0; j < providers.length; j++) {
                                if (providers[j] && providers[j].providerType)
                                    pluginTypes.push(providers[j].providerType)
                            }
                        }
                        return base.concat(pluginTypes)
                    }
                    displayFor: function(name) { return Labels.option(name) }
                }
                AppTextField {
                    id: addProviderNameField
                    width: Math.min(200, parent.width)
                    placeholderText: qsTr("Name (optional)")
                    Accessible.name: qsTr("Provider name")
                    Accessible.description: qsTr("Optional unique name for the new provider; press Enter to add")
                    onAccepted: root.submitAddProvider()
                }
                AppButton {
                    id: addProviderButton
                    objectName: "addProviderButton"
                    text: qsTr("Add provider")
                    iconName: "plus"
                    variant: "secondary"
                    enabled: addProviderCombo.currentIndex >= 0
                    onClicked: root.submitAddProvider()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            objectName: "pluginManagerCard"
            title: qsTr("Translator plugins")
            subtitle: qsTr("Opt-in Python plugins in the Crescent config folder. Disabled by default; enabling runs plugin code with your user permissions.")

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Badge {
                    objectName: "pluginCountBadge"
                    text: App.pluginsBusy
                          ? qsTr("Scanning…")
                          : App.plugins.length + qsTr(" installed")
                    tone: App.pluginsBusy ? "accent" : "muted"
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: App.pluginsDirectory
                    textFormat: Text.PlainText
                    color: Colors.colors.textMuted
                    font.family: Colors.monoFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    elide: Text.ElideMiddle
                }
                AppButton {
                    objectName: "refreshPluginsButton"
                    text: qsTr("Refresh")
                    iconName: "refresh-cw"
                    variant: "ghost"
                    compact: true
                    onClicked: App.refreshPlugins()
                }
            }

            Text {
                visible: App.plugins.length === 0 && !App.pluginsBusy
                Layout.fillWidth: true
                text: qsTr("No Python plugins installed. Add a module to the plugins folder and see docs/plugins.md for the register() / Translator contract.")
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }

            Repeater {
                model: App.plugins
                ColumnLayout {
                    id: pluginRow
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 6

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: Colors.colors.divider
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        StatusDot {
                            state: pluginRow.modelData.status === "ready" ? "ok"
                                 : (pluginRow.modelData.status === "error" ? "down" : "idle")
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 1
                            Text {
                                Layout.fillWidth: true
                                text: pluginRow.modelData.name || pluginRow.modelData.id || ""
                                color: pluginRow.modelData.enabled ? Colors.colors.textPrimary
                                                                    : Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                text: (pluginRow.modelData.id || "")
                                      + (pluginRow.modelData.version
                                         ? " · " + pluginRow.modelData.version : "")
                                color: Colors.colors.textMuted
                                font.family: Colors.monoFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                elide: Text.ElideRight
                            }
                        }
                        Badge {
                            text: pluginRow.modelData.status === "ready" ? qsTr("Loaded")
                                  : (pluginRow.modelData.status === "error" ? qsTr("Error")
                                  : (pluginRow.modelData.status === "disabled" ? qsTr("Disabled")
                                  : pluginRow.modelData.status))
                            tone: pluginRow.modelData.status === "ready" ? "success"
                                  : (pluginRow.modelData.status === "error" ? "danger" : "muted")
                        }
                        AppSwitch {
                            objectName: "pluginEnableSwitch-" + (pluginRow.modelData.id || "")
                            checked: !!pluginRow.modelData.enabled
                            onToggled: App.setPluginEnabled(pluginRow.modelData.id, checked)
                            Accessible.name: qsTr("Enable plugin ") + (pluginRow.modelData.id || "")
                        }
                    }

                    Text {
                        visible: (pluginRow.modelData.description || "") !== ""
                        Layout.fillWidth: true
                        text: pluginRow.modelData.description || ""
                        textFormat: Text.PlainText
                        color: Colors.colors.textSecondary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        wrapMode: Text.Wrap
                    }

                    Text {
                        objectName: "pluginErrorText-" + (pluginRow.modelData.id || "")
                        visible: (pluginRow.modelData.error || "") !== ""
                        Layout.fillWidth: true
                        text: pluginRow.modelData.error || ""
                        textFormat: Text.PlainText
                        color: Colors.colors.warning
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        wrapMode: Text.Wrap
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        visible: (pluginRow.modelData.providers || []).length > 0

                        Repeater {
                            model: pluginRow.modelData.providers || []
                            RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 8
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    spacing: 0
                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.name || modelData.id || ""
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        visible: (modelData.description || "") !== ""
                                        Layout.fillWidth: true
                                        text: modelData.description || ""
                                        textFormat: Text.PlainText
                                        color: Colors.colors.textMuted
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontMicro
                                        wrapMode: Text.Wrap
                                    }
                                }
                                Badge {
                                    text: modelData.id || ""
                                    tone: "muted"
                                }
                                AppButton {
                                    objectName: "pluginAddProviderButton-"
                                                + (pluginRow.modelData.id || "") + "-"
                                                + (modelData.id || "")
                                    text: qsTr("Add provider")
                                    variant: "secondary"
                                    compact: true
                                    enabled: !!(pluginRow.modelData.enabled && pluginRow.modelData.loaded)
                                    onClicked: App.addProviderInstance(
                                                   modelData.providerType,
                                                   modelData.id || pluginRow.modelData.id)
                                }
                            }
                        }
                    }

                    Text {
                        visible: pluginRow.modelData.enabled
                                 && pluginRow.modelData.loaded
                                 && (pluginRow.modelData.providers || []).length === 0
                        Layout.fillWidth: true
                        text: qsTr("This plugin loaded but did not register any translator providers.")
                        color: Colors.colors.warning
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        wrapMode: Text.Wrap
                    }
                }
            }
        }

        Card {
            Layout.fillWidth: true
            objectName: "argosManagerCard"
            title: qsTr("Argos Translate (offline)")
            subtitle: qsTr("Optional local translation models. Installs and removals run in the background.")

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Badge {
                    objectName: "argosStatusBadge"
                    text: root.argosStatusLabel()
                    tone: root.argosStatusTone()
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: App.argosBusy
                          ? (App.argosStage !== "" ? App.argosStage
                                                   : qsTr("Working on Argos language package…"))
                          : (App.argosAvailable
                             ? qsTr("Installed language pairs can be removed below; add Argos to the provider chain above.")
                             : qsTr("Argos Translate is an optional offline provider."))
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    wrapMode: Text.Wrap
                }
                AppButton {
                    objectName: "argosRefreshButton"
                    text: qsTr("Refresh")
                    iconName: "refresh-cw"
                    variant: "ghost"
                    compact: true
                    enabled: !App.argosBusy
                    onClicked: App.refreshArgosModels()
                }
            }

            Rectangle {
                visible: App.argosBusy
                Layout.fillWidth: true
                implicitHeight: 4
                radius: 2
                color: Colors.colors.surface0
                Rectangle {
                    width: parent.width * Math.max(0, Math.min(1, App.argosProgress))
                    height: parent.height
                    radius: parent.radius
                    color: Colors.colors.accent
                }
            }

            Text {
                objectName: "argosErrorText"
                visible: App.argosError !== ""
                Layout.fillWidth: true
                text: App.argosError
                textFormat: Text.PlainText
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6
                visible: App.argosInstalledPairs.length > 0
                Text {
                    text: qsTr("Installed language pairs")
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                }
                Repeater {
                    model: App.argosInstalledPairs
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 8
                        Text {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: modelData.label || modelData.pair || ""
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            elide: Text.ElideRight
                        }
                        Badge {
                            text: modelData.pair || ""
                            tone: "muted"
                        }
                        AppButton {
                            text: qsTr("Remove")
                            variant: "ghostDanger"
                            compact: true
                            enabled: !App.argosBusy
                            onClicked: App.removeArgosPair(modelData.from_code,
                                                           modelData.to_code)
                        }
                    }
                }
            }

            Text {
                visible: App.argosAvailable && App.argosInstalledPairs.length === 0
                Layout.fillWidth: true
                text: qsTr("No Argos language pairs installed yet. Pick a source and target language and install a pair.")
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppComboBox {
                    id: argosFromCombo
                    objectName: "argosFromCombo"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 180
                    model: App.languages
                    currentIndex: 0
                    enabled: !App.argosBusy
                    Accessible.name: qsTr("Argos source language")
                }
                AppComboBox {
                    id: argosToCombo
                    objectName: "argosToCombo"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 180
                    model: App.languages
                    currentIndex: Math.min(1, Math.max(0, App.languages.length - 1))
                    enabled: !App.argosBusy
                    Accessible.name: qsTr("Argos target language")
                }
                AppButton {
                    objectName: "argosInstallPairButton"
                    text: App.argosBusy && App.argosOperation === "install"
                          ? qsTr("Installing…") : qsTr("Install pair")
                    iconName: "download"
                    variant: "secondary"
                    compact: true
                    loading: App.argosBusy && App.argosOperation === "install"
                    enabled: App.argosAvailable && !App.argosBusy
                             && argosFromCombo.currentIndex >= 0
                             && argosToCombo.currentIndex >= 0
                    onClicked: App.installArgosPair(argosFromCombo.currentText,
                                                    argosToCombo.currentText)
                }
                AppButton {
                    objectName: "argosCancelButton"
                    visible: App.argosBusy
                    text: qsTr("Cancel")
                    variant: "ghost"
                    compact: true
                    onClicked: App.cancelArgosOperation()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Languages")

            SettingRow {
                resetKey: "src_lang"
                label: qsTr("Source language")
                description: qsTr("Not set or Auto guesses from the OCR text when Auto-detect is enabled")
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "src_lang"
                    firstItemIsEmpty: true
                    secondItemIsAuto: true
                    model: {
                        var list = [qsTr("Not set"), qsTr("Auto")].concat(App.languages)
                        var v = App.settings.values.src_lang
                        if (v && v.toLowerCase() !== "auto" && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    Accessible.name: qsTr("Source language")
                }
            }
            SettingRow {
                resetKey: "dst_lang"
                label: qsTr("Target language")
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "dst_lang"
                    firstItemIsEmpty: true
                    model: {
                        var list = [qsTr("Not set")].concat(App.languages)
                        var v = App.settings.values.dst_lang
                        if (v && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    Accessible.name: qsTr("Target language")
                }
            }
            SettingRow {
                resetKey: "auto_detect_lang"
                label: qsTr("Auto-detect language")
                description: qsTr("Guess the source language from the OCR text")
                SettingSwitch {
                    configKey: "auto_detect_lang"
                    Accessible.name: qsTr("Auto-detect language")
                }
            }
            SettingRow {
                resetKey: "context_lines"
                label: qsTr("Context lines")
                description: qsTr("Previous source lines sent to local models")
                SettingSpinBox {
                    configKey: "context_lines"
                    from: 0; to: 20
                    Accessible.name: qsTr("Context lines")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Caching & throttling")
            subtitle: qsTr("SQLite cache, in-memory LRU, and delay between requests")

            SettingRow {
                resetKey: "use_trans_cache"
                label: qsTr("Use translation cache")
                SettingSwitch {
                    configKey: "use_trans_cache"
                    Accessible.name: qsTr("Use translation cache")
                }
            }
            SettingRow {
                resetKey: "request_interval"
                label: qsTr("Request interval")
                description: qsTr("Seconds to wait between translator calls")
                SettingSpinBox {
                    configKey: "request_interval"
                    from: 0; to: 50
                    scaleFactor: 10
                    Accessible.name: qsTr("Request interval")
                    textFromValue: function(value, locale) { return (value / 10).toFixed(1) + " s" }
                    valueFromText: function(text, locale) {
                        var cleaned = String(text).replace(/[^\d.-]/g, "")
                        var parsed = parseFloat(cleaned)
                        return isFinite(parsed) ? Math.round(parsed * 10) : value
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 1
                color: Colors.colors.divider
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: 2
                    RowLayout {
                        spacing: 8
                        Text {
                            text: qsTr("Translation cache")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            font.weight: Font.Medium
                        }
                        Badge {
                            text: {
                                var s = App.cacheStats || ({})
                                if (s.status === "disabled") return qsTr("Disabled")
                                if (s.status === "unavailable" || s.status === "error") return qsTr("Unavailable")
                                return qsTr("Active")
                            }
                            tone: {
                                var s = App.cacheStats || ({})
                                if (s.status === "disabled") return "muted"
                                if (s.status === "unavailable" || s.status === "error") return "warning"
                                return "success"
                            }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.cacheSummary()
                        color: Colors.colors.textSecondary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        wrapMode: Text.Wrap
                    }
                }
                AppButton {
                    text: qsTr("Refresh")
                    iconName: "refresh-cw"
                    variant: "ghost"
                    compact: true
                    onClicked: App.refreshCacheStats()
                }
                AppButton {
                    objectName: "clearCacheButton"
                    text: App.cacheClearing ? qsTr("Clearing…") : qsTr("Clear cache")
                    iconName: "trash-2"
                    variant: "secondary"
                    compact: true
                    loading: App.cacheClearing
                    enabled: !App.cacheClearing
                    onClicked: App.clearTranslationCache()
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Context & glossary")
            subtitle: qsTr("Sent to LLM translators (global fallback for all LLM instances)")

            SettingRow {
                resetKey: "game_context_enabled"
                label: qsTr("Enable context & glossary")
                description: qsTr("Send context and glossary to Ollama and OpenAI-compatible models")
                SettingSwitch {
                    configKey: "game_context_enabled"
                    Accessible.name: qsTr("Enable context and glossary")
                }
            }
            SettingRow {
                label: qsTr("Preset")
                description: qsTr("Fill context from a template")
                RowLayout {
                    spacing: 8
                    AppComboBox {
                        id: globalPresetCombo
                        Layout.preferredWidth: 190
                        Accessible.name: qsTr("Context preset")
                        model: App.contextPresets.map(function(p) { return p.name })
                    }
                    AppButton {
                        text: qsTr("Apply")
                        variant: "secondary"
                        enabled: globalPresetCombo.currentIndex >= 0
                                 && globalPresetCombo.currentIndex < App.contextPresets.length
                        onClicked: {
                            var p = App.contextPresets[globalPresetCombo.currentIndex]
                            if (p)
                                App.applyContextPreset(p.id, "settings")
                        }
                    }
                }
            }
            RowLayout {
                visible: App.settings.values.game_context_enabled
                Layout.fillWidth: true
                spacing: 6
                Text {
                    text: qsTr("Context")
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    Layout.fillWidth: true
                }
                ResetButton {
                    visible: App.settings.values.game_context !== App.settings.defaults.game_context
                    onClicked: App.settings.resetValue("game_context")
                }
            }
            AppTextArea {
                id: globalContextField
                visible: App.settings.values.game_context_enabled
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(92, contentHeight + topPadding + bottomPadding)
                placeholderText: qsTr("Genre, tone, setting, and translation rules for LLM models")
                Accessible.name: qsTr("Global game context")
                Accessible.description: qsTr("Genre, tone, setting, and translation rules for LLM models")
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                Component.onCompleted: syncText(App.settings.values.game_context || "", true)
                Connections {
                    target: App.settings
                    function onValuesChanged() {
                        globalContextField.syncText(App.settings.values.game_context || "", false)
                    }
                }
                onTextChanged: {
                    if (activeFocus && text !== (App.settings.values.game_context || ""))
                        App.settings.setValue("game_context", text)
                }
            }
            Text {
                visible: App.settings.values.game_context_enabled
                text: qsTr("Glossary")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            AppTextArea {
                id: globalGlossaryField
                visible: App.settings.values.game_context_enabled
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(80, contentHeight + topPadding + bottomPadding)
                placeholderText: qsTr("Source = Target")
                Accessible.name: qsTr("Global glossary")
                Accessible.description: qsTr("One source = target glossary entry per line")
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontSmall
                Component.onCompleted: syncText(App.settings.values.glossary_text || "", true)
                Connections {
                    target: App.settings
                    function onValuesChanged() {
                        globalGlossaryField.syncText(App.settings.values.glossary_text || "", false)
                    }
                }
                onTextChanged: {
                    if (activeFocus && text !== (App.settings.values.glossary_text || ""))
                        App.settings.setValue("glossary_text", text)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("LLM system prompt")
            subtitle: qsTr("Fallback for Ollama and OpenAI-compatible instances without an instance-specific prompt")

            AppTextArea {
                id: llmPromptField
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(64, contentHeight + topPadding + bottomPadding)
                placeholderText: qsTr("Leave empty for the default game translator prompt")
                Accessible.name: qsTr("LLM system prompt")
                Accessible.description: qsTr("Fallback system prompt for LLM providers without an instance-specific prompt")
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                Component.onCompleted: syncText(App.settings.values.llm_system_prompt || "", true)
                Connections {
                    target: App.settings
                    function onValuesChanged() {
                        llmPromptField.syncText(App.settings.values.llm_system_prompt || "", false)
                    }
                }
                onTextChanged: {
                    if (activeFocus && text !== (App.settings.values.llm_system_prompt || ""))
                        App.settings.setValue("llm_system_prompt", text)
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
