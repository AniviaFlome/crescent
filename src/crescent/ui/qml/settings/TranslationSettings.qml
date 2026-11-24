import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

ScrollView {
    id: root
    clip: true
    rightPadding: Colors.metrics.spacing12
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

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
                description: "Auto guesses from the OCR text"
                AppComboBox {
                    Layout.preferredWidth: 200
                    model: ["Auto"].concat(App.languages)
                    currentIndex: {
                        var v = App.settings.values.src_lang
                        if (!v || v.toLowerCase() === "auto") return 0
                        return Math.max(0, model.indexOf(v))
                    }
                    onActivated: App.settings.setValue("src_lang", currentIndex === 0 ? "auto" : model[currentIndex])
                }
            }
            SettingRow {
                resetKey: "dst_lang"
                label: "Target language"
                AppComboBox {
                    Layout.preferredWidth: 200
                    model: {
                        var list = App.languages.slice()
                        var v = App.settings.values.dst_lang
                        if (v && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.dst_lang || "English"))
                    onActivated: App.settings.setValue("dst_lang", model[currentIndex])
                }
            }
            SettingRow {
                resetKey: "auto_detect_lang"
                label: "Auto-detect language"
                description: "Guess the source language from the OCR text"
                AppSwitch {
                    checked: App.settings.values.auto_detect_lang
                    onToggled: App.settings.setValue("auto_detect_lang", checked)
                }
            }
            SettingRow {
                resetKey: "context_lines"
                label: "Context lines"
                description: "Previous source lines sent to local models"
                AppSpinBox {
                    from: 0; to: 20
                    value: App.settings.values.context_lines
                    onValueModified: App.settings.setValue("context_lines", value)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Google (free)"
            subtitle: "No setup required"

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Test Google"
                    iconName: "zap"
                    onClicked: App.testProvider("google")
                }
                Item { Layout.fillWidth: true }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "DeepL"
            subtitle: "Requires an API key"

            SettingRow {
                resetKey: "deepl_api_key"
                label: "API key"
                description: App.secretsEncrypted
                             ? "Encrypted at rest in ~/.config/crescent/config.json"
                             : "Stored in config.json (install 'cryptography' to encrypt)"
                SecretField {
                    fieldWidth: 240
                    configKey: "deepl_api_key"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Test DeepL"
                    iconName: "zap"
                    onClicked: App.testProvider("deepl")
                }
                Item { Layout.fillWidth: true }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Caching & throttling"
            subtitle: "Luna-style: sqlite cache + delay between requests"

            SettingRow {
                resetKey: "use_trans_cache"
                label: "Use translation cache"
                AppSwitch {
                    checked: App.settings.values.use_trans_cache
                    onToggled: App.settings.setValue("use_trans_cache", checked)
                }
            }
            SettingRow {
                resetKey: "request_interval"
                label: "Request interval"
                description: "Seconds to wait between translator calls"
                AppSpinBox {
                    from: 0; to: 50
                    textFromValue: function(value, locale) { return (value / 10).toFixed(1) + " s" }
                    valueFromText: function(text, locale) { return Math.round(parseFloat(text) * 10) }
                    value: Math.round(Number(App.settings.values.request_interval) * 10)
                    onValueModified: App.settings.setValue("request_interval", value / 10.0)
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
                    Layout.preferredWidth: 200
                    configKey: "openai_model"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Test LLM"
                    iconName: "zap"
                    onClicked: App.testProvider("openai-compat")
                }
                Item { Layout.fillWidth: true }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Context & glossary (opt-in)"
            subtitle: "Generic for any game or media — sent to LLM translators only when enabled; profiles can override"

            SettingRow {
                resetKey: "game_context_enabled"
                label: "Enable context & glossary"
                description: "Off by default. Turn on to send the context note and glossary below to Ollama / OpenAI-compatible models"
                AppSwitch {
                    checked: App.settings.values.game_context_enabled
                    onToggled: App.settings.setValue("game_context_enabled", checked)
                }
            }
            SettingRow {
                visible: App.settings.values.game_context_enabled
                resetKey: "game_context"
                label: "Context"
                description: "Genre, tone or setting hint for any game"
                SettingTextField {
                    Layout.preferredWidth: 280
                    configKey: "game_context"
                    placeholderText: "e.g. Visual novel / RPG; keep tone and names consistent"
                }
            }
            Text {
                visible: App.settings.values.game_context_enabled
                text: "Glossary (one 'Source = Target' or 'Source -> Target' pair per line)"
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            TextArea {
                id: globalGlossaryField
                visible: App.settings.values.game_context_enabled
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(80, contentHeight + topPadding + bottomPadding)
                text: App.settings.values.glossary_text || ""
                placeholderText: "Character Name = Translated Name"
                wrapMode: TextArea.Wrap
                color: Colors.colors.textPrimary
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontSmall
                background: Rectangle {
                    radius: Colors.metrics.radiusSm
                    color: Colors.colors.inputBg
                    border.width: 1
                    border.color: globalGlossaryField.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
                }
                onTextChanged: {
                    if (text !== (App.settings.values.glossary_text || ""))
                        App.settings.setValue("glossary_text", text)
                }
            }
            Text {
                text: "Custom LLM system prompt (optional · empty uses built-in prompt)"
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            TextArea {
                id: llmPromptField
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(64, contentHeight + topPadding + bottomPadding)
                text: App.settings.values.llm_system_prompt || ""
                placeholderText: "Leave empty for the default game translator prompt"
                wrapMode: TextArea.Wrap
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                background: Rectangle {
                    radius: Colors.metrics.radiusSm
                    color: Colors.colors.inputBg
                    border.width: 1
                    border.color: llmPromptField.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
                }
                onTextChanged: {
                    if (text !== (App.settings.values.llm_system_prompt || ""))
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
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Test LibreTranslate"
                    iconName: "zap"
                    onClicked: App.testProvider("libre")
                }
                Item { Layout.fillWidth: true }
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
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Test Lingva"
                    iconName: "zap"
                    onClicked: App.testProvider("lingva")
                }
                Item { Layout.fillWidth: true }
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
                    placeholderText: "pick or type a tag"
                    model: App.ollamaModels
                    value: App.settings.values.ollama_model
                    onValueEdited: function(text) {
                        App.settings.setValue("ollama_model", text.trim())
                    }
                    onActivated: App.settings.setValue("ollama_model", model[currentIndex])
                    onAccepted: App.settings.setValue("ollama_model", editText.trim())
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    text: "Refresh models"
                    iconName: "refresh-cw"
                    onClicked: App.refreshOllamaModels()
                }
                AppButton {
                    text: "Test Ollama"
                    iconName: "zap"
                    onClicked: App.testProvider("ollama")
                }
                Item { Layout.fillWidth: true }
                Badge {
                    text: App.ollamaStatus
                    tone: App.ollamaStatus === "ready" ? "success" : "muted"
                }
            }
            SettingRow {
                resetKey: "ollama_num_predict"
                label: "num_predict"
                description: "Maximum tokens generated per line"
                AppSpinBox {
                    from: 64; to: 4096; stepSize: 64
                    value: App.settings.values.ollama_num_predict
                    onValueModified: App.settings.setValue("ollama_num_predict", value)
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
