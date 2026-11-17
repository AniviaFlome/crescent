import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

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
                    model: ["Auto", "Japanese", "English", "Chinese (Simplified)", "Chinese (Traditional)", "Korean", "French", "German", "Spanish", "Portuguese", "Russian"]
                    currentIndex: {
                        var v = App.settings.values.src_lang
                        if (!v || v.toLowerCase() === "auto") return 0
                        return Math.max(0, model.indexOf(v))
                    }
                    displayText: App.settings.values.src_lang || "Auto"
                    onActivated: App.settings.setValue("src_lang", currentIndex === 0 ? "auto" : model[currentIndex])
                }
            }
            SettingRow {
                resetKey: "dst_lang"
                label: "Target language"
                AppTextField {
                    Layout.preferredWidth: 200
                    text: App.settings.values.dst_lang
                    onEditingFinished: App.settings.setValue("dst_lang", text)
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
                description: "Stored in ~/.config/crescent/config.json"
                AppTextField {
                    Layout.preferredWidth: 260
                    echoMode: TextInput.Password
                    text: App.settings.values.deepl_api_key
                    onEditingFinished: App.settings.setValue("deepl_api_key", text)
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
                AppTextField {
                    Layout.preferredWidth: 260
                    text: App.settings.values.openai_endpoint
                    onEditingFinished: App.settings.setValue("openai_endpoint", text)
                }
            }
            SettingRow {
                resetKey: "openai_api_key"
                label: "API key"
                AppTextField {
                    Layout.preferredWidth: 260
                    echoMode: TextInput.Password
                    text: App.settings.values.openai_api_key
                    onEditingFinished: App.settings.setValue("openai_api_key", text)
                }
            }
            SettingRow {
                resetKey: "openai_model"
                label: "Model"
                AppTextField {
                    Layout.preferredWidth: 200
                    text: App.settings.values.openai_model
                    onEditingFinished: App.settings.setValue("openai_model", text)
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
                AppTextField {
                    Layout.preferredWidth: 260
                    text: App.settings.values.libre_host
                    onEditingFinished: App.settings.setValue("libre_host", text)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Ollama"
            subtitle: "Background-only: Crescent never starts or pulls models"

            SettingRow {
                resetKey: "ollama_host"
                label: "Host"
                AppTextField {
                    Layout.preferredWidth: 260
                    text: App.settings.values.ollama_host
                    onEditingFinished: App.settings.setValue("ollama_host", text)
                }
            }
            SettingRow {
                resetKey: "ollama_model"
                label: "Model"
                description: "Pick from /api/tags or type a tag"
                ColumnLayout {
                    spacing: 6
                    AppComboBox {
                        Layout.preferredWidth: 240
                        model: App.ollamaModels
                        currentIndex: model.indexOf(App.settings.values.ollama_model)
                        displayText: currentIndex >= 0 ? currentText : (App.settings.values.ollama_model || "Refresh to discover models")
                        onActivated: App.settings.setValue("ollama_model", model[currentIndex])
                    }
                    AppTextField {
                        Layout.preferredWidth: 240
                        text: App.settings.values.ollama_model
                        onEditingFinished: App.settings.setValue("ollama_model", text)
                    }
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
