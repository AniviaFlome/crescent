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

    component ProviderTestRow: RowLayout {
        required property string providerKey
        required property string buttonText
        readonly property var probe: App.providerTestResults[providerKey] || null
        readonly property bool testing: !!(probe && probe.status === "checking")
        readonly property string detailText: probe ? String(probe.detail || "") : ""
        Layout.fillWidth: true
        spacing: 8

        AppButton {
            text: parent.testing ? "Testing…" : parent.buttonText
            iconName: "zap"
            loading: parent.testing
            enabled: !parent.testing
            onClicked: App.testProvider(parent.providerKey)
        }
        StatusDot {
            visible: parent.probe !== null && !parent.testing
            state: !parent.probe ? "idle" : (parent.probe.status === "ok" ? "ok" : "down")
        }
        Text {
            visible: parent.detailText !== ""
            text: parent.detailText
            textFormat: Text.PlainText
            color: (parent.probe && parent.probe.status === "down")
                   ? Colors.colors.warning : Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        Item {
            visible: parent.detailText === ""
            Layout.fillWidth: true
        }
    }

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: "In-Place (In-Game) Display"
            subtitle: "Render translations directly over game text, matching font, color, and background"

            SettingRow {
                resetKey: "overlay_anchor"
                label: "Enable in-place mode"
                description: "Replaces original sentences in-game instead of showing a subtitle bar"
                AppSwitch {
                    checked: App.settings.values.overlay_anchor === "inplace"
                    onToggled: App.settings.setValue("overlay_anchor", checked ? "inplace" : "above")
                    Accessible.name: "Enable in-place mode"
                }
            }

            SettingRow {
                label: "In-place blending & font matching"
                description: "Configure smart inpaint, font archetype matching, and HUD noise filtering"
                AppButton {
                    text: "Open Overlay settings…"
                    variant: "ghost"
                    onClicked: App.setSettingsPage(4)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Provider chain"
            subtitle: "Tried in order. The first success wins."

            Repeater {
                model: App.providers

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Colors.metrics.spacing8

                    ProviderRow {
                        Layout.fillWidth: true
                        display: (index + 1) + ". " + model.display
                        status: model.status
                        detail: model.detail
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Colors.metrics.spacing8
                        AppSwitch {
                            text: "Enabled"
                            checked: model.enabled
                            onToggled: App.setProviderEnabled(index, checked)
                        }
                        Item { Layout.fillWidth: true }
                        IconButton {
                            iconName: "arrow-up"
                            tooltip: "Move up"
                            enabled: index > 0
                            onClicked: App.moveProviderUp(index)
                        }
                        IconButton {
                            iconName: "arrow-down"
                            tooltip: "Move down"
                            enabled: index < App.providers.count - 1
                            onClicked: App.moveProviderDown(index)
                        }
                        IconButton {
                            iconName: "trash-2"
                            tooltip: "Remove provider"
                            onClicked: App.removeProvider(index)
                        }
                    }
                }
            }

            Flow {
                Layout.fillWidth: true
                spacing: 8

                AppComboBox {
                    id: addProviderCombo
                    width: Math.min(220, parent.width)
                    model: ["google", "bing", "mymemory", "lingva", "libre", "deepl", "ollama", "openai-compat"]
                    displayFor: function(name) { return Labels.option(name) }
                }
                AppButton {
                    text: "Add provider"
                    iconName: "plus"
                    variant: "secondary"
                    enabled: App.providerNames.indexOf(addProviderCombo.currentText) < 0
                    onClicked: App.addProvider(
                        addProviderCombo.model[addProviderCombo.currentIndex])
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Languages"

            SettingRow {
                resetKey: "src_lang"
                label: "Source language"
                description: "Not set or Auto guesses from the OCR text when Auto-detect is enabled"
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "src_lang"
                    firstItemIsEmpty: true
                    secondItemIsAuto: true
                    model: {
                        var list = ["Not set", "Auto"].concat(App.languages)
                        var v = App.settings.values.src_lang
                        if (v && v.toLowerCase() !== "auto" && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    Accessible.name: "Source language"
                }
            }
            SettingRow {
                resetKey: "dst_lang"
                label: "Target language"
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "dst_lang"
                    firstItemIsEmpty: true
                    model: {
                        var list = ["Not set"].concat(App.languages)
                        var v = App.settings.values.dst_lang
                        if (v && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    Accessible.name: "Target language"
                }
            }
            SettingRow {
                resetKey: "auto_detect_lang"
                label: "Auto-detect language"
                description: "Guess the source language from the OCR text"
                SettingSwitch {
                    configKey: "auto_detect_lang"
                    Accessible.name: "Auto-detect language"
                }
            }
            SettingRow {
                resetKey: "context_lines"
                label: "Context lines"
                description: "Previous source lines sent to local models"
                SettingSpinBox {
                    configKey: "context_lines"
                    from: 0; to: 20
                    Accessible.name: "Context lines"
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Google"
            subtitle: App.providerNames.indexOf("google") >= 0
                      ? "Active in provider chain · no setup required"
                      : "Not in provider chain · no setup required"

            ProviderTestRow {
                providerKey: "google"
                buttonText: "Test Google"
            }
        }

        Card {
            Layout.fillWidth: true
            title: "DeepL"
            subtitle: App.providerNames.indexOf("deepl") >= 0
                      ? "Active in provider chain · requires an API key"
                      : "Not in provider chain · requires an API key"

            SettingRow {
                resetKey: "deepl_api_key"
                label: "API key"
                description: App.secretsEncrypted
                             ? "Encrypted at rest in config.json (config folder)"
                             : "Stored in config.json (install 'cryptography' to encrypt)"
                SecretField {
                    fieldWidth: 240
                    configKey: "deepl_api_key"
                }
            }
            ProviderTestRow {
                providerKey: "deepl"
                buttonText: "Test DeepL"
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Caching & throttling"
            subtitle: "SQLite cache and delay between requests"

            SettingRow {
                resetKey: "use_trans_cache"
                label: "Use translation cache"
                SettingSwitch {
                    configKey: "use_trans_cache"
                    Accessible.name: "Use translation cache"
                }
            }
            SettingRow {
                resetKey: "request_interval"
                label: "Request interval"
                description: "Seconds to wait between translator calls"
                SettingSpinBox {
                    configKey: "request_interval"
                    from: 0; to: 50
                    scaleFactor: 10
                    Accessible.name: "Request interval"
                    textFromValue: function(value, locale) { return (value / 10).toFixed(1) + " s" }
                    valueFromText: function(text, locale) {
                        var cleaned = String(text).replace(/[^\d.-]/g, "")
                        var parsed = parseFloat(cleaned)
                        return isFinite(parsed) ? Math.round(parsed * 10) : value
                    }
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "LLM (OpenAI-compatible)"
            subtitle: "Covers DeepSeek / Gemini / Claude / Qwen / OpenRouter / Groq presets"

            SettingRow {
                resetKey: "openai_endpoint"
                label: "Endpoint"
                SettingTextField {
                    Layout.preferredWidth: 260
                    configKey: "openai_endpoint"
                }
            }
            SettingRow {
                resetKey: "openai_api_key"
                label: "API key"
                description: App.secretsEncrypted
                             ? "Encrypted at rest in config.json"
                             : "Stored in config.json (encryption unavailable)"
                SecretField {
                    fieldWidth: 240
                    configKey: "openai_api_key"
                }
            }
            SettingRow {
                resetKey: "openai_model"
                label: "Model"
                SettingTextField {
                    Layout.preferredWidth: 240
                    configKey: "openai_model"
                    placeholderText: "e.g. deepseek-chat, gemini-2.5-flash"
                }
            }
            ProviderTestRow {
                providerKey: "openai-compat"
                buttonText: "Test LLM"
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Context & glossary"
            subtitle: "Sent to LLM translators"

            SettingRow {
                resetKey: "game_context_enabled"
                label: "Enable context & glossary"
                description: "Send context and glossary to Ollama and OpenAI-compatible models"
                SettingSwitch {
                    configKey: "game_context_enabled"
                    Accessible.name: "Enable context and glossary"
                }
            }
            SettingRow {
                label: "Preset"
                description: "Fill context from a template"
                RowLayout {
                    spacing: 8
                    AppComboBox {
                        id: globalPresetCombo
                        Layout.preferredWidth: 190
                        Accessible.name: "Context preset"
                        model: App.contextPresets.map(function(p) { return p.name })
                    }
                    AppButton {
                        text: "Apply"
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
                    text: "Context"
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
                placeholderText: "Genre, tone, setting, and translation rules for LLM models"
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
                text: "Glossary"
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
                placeholderText: "Source = Target"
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
            title: "LLM system prompt"
            subtitle: "Applies to Ollama and OpenAI-compatible translators even when Context & glossary is off"

            AppTextArea {
                id: llmPromptField
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(64, contentHeight + topPadding + bottomPadding)
                placeholderText: "Leave empty for the default game translator prompt"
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

        Card {
            Layout.fillWidth: true
            title: "LibreTranslate"
            subtitle: "Self-hosted or public instance"

            SettingRow {
                resetKey: "libre_host"
                label: "Host"
                SettingTextField {
                    Layout.preferredWidth: 260
                    configKey: "libre_host"
                }
            }
            ProviderTestRow {
                providerKey: "libre"
                buttonText: "Test LibreTranslate"
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Lingva"
            subtitle: "Self-hosted or public Google-scrape instance"

            SettingRow {
                resetKey: "lingva_host"
                label: "Host"
                SettingTextField {
                    Layout.preferredWidth: 260
                    configKey: "lingva_host"
                }
            }
            ProviderTestRow {
                providerKey: "lingva"
                buttonText: "Test Lingva"
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Ollama"
            subtitle: "Background-only: Crescent never starts or pulls models"

            SettingRow {
                resetKey: "ollama_host"
                label: "Host"
                SettingTextField {
                    Layout.preferredWidth: 260
                    configKey: "ollama_host"
                }
            }
            SettingRow {
                resetKey: "ollama_model"
                label: "Model"
                description: "Pick a discovered tag or type your own. Refresh re-scans /api/tags."
                EditableComboBox {
                    Layout.preferredWidth: 260
                    placeholderText: "Pick or type a tag"
                    model: App.ollamaModels
                    value: App.settings.values.ollama_model
                    onValueEdited: function(text) {
                        App.settings.setValue("ollama_model", text)
                    }
                    onActivated: App.settings.setValue("ollama_model", model[currentIndex])
                    onAccepted: App.settings.setValue("ollama_model", editText.trim())
                }
            }
            RowLayout {
                readonly property var probe: App.providerTestResults["ollama"] || null
                readonly property bool testing: !!(probe && probe.status === "checking")
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Refresh models"
                    iconName: "refresh-cw"
                    onClicked: App.refreshOllamaModels()
                }
                AppButton {
                    text: parent.testing ? "Testing…" : "Test Ollama"
                    iconName: "zap"
                    loading: parent.testing
                    enabled: !parent.testing
                    onClicked: App.testProvider("ollama")
                }
                Item { Layout.fillWidth: true }
                Badge {
                    Layout.maximumWidth: 220
                    text: App.ollamaStatus
                          ? (App.ollamaStatus.charAt(0).toUpperCase() + App.ollamaStatus.slice(1))
                          : ""
                    tone: App.ollamaStatus === "ready" ? "success" : "muted"
                }
            }
            SettingRow {
                resetKey: "ollama_num_predict"
                label: "num_predict"
                description: "Maximum tokens generated per line"
                SettingSpinBox {
                    configKey: "ollama_num_predict"
                    from: 64; to: 4096; stepSize: 64
                    Accessible.name: "Ollama num_predict"
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
