import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "Labels.js" as Labels

Card {
    id: root
    objectName: "profileLearningCard"

    Layout.fillWidth: true
    title: "Context, glossary & OCR overrides"
    subtitle: "Per-profile overrides; leave inherited to follow global settings."

                        SettingRow {
                            resetKey: "ocr_color_mode"
                            resetTarget: "profile"
                            label: "OCR color filter"
                            AppComboBox {
                                id: profileOcrColorCombo
                                Layout.preferredWidth: 200
                                Accessible.name: "OCR color filter"
                                model: ["gray", "color", "bright"]
                                displayFor: function(name) { return Labels.option(name) }
                                function syncIndex() {
                                    currentIndex = Math.max(0, model.indexOf(
                                        App.profileEditor.effectiveValues.ocr_color_mode || "gray"))
                                }
                                Component.onCompleted: syncIndex()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileOcrColorCombo.syncIndex() }
                                }
                                onActivated: App.profileEditor.setValue("ocr_color_mode", model[currentIndex])
                            }
                        }
                        SettingRow {
                            resetKey: "ocr_vertical_text"
                            resetTarget: "profile"
                            label: "Vertical text (RTL)"
                            AppSwitch {
                                id: profileVertSwitch
                                Accessible.name: "Vertical text (RTL)"
                                function syncChecked() { checked = !!App.profileEditor.effectiveValues.ocr_vertical_text }
                                Component.onCompleted: syncChecked()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileVertSwitch.syncChecked() }
                                }
                                onToggled: App.profileEditor.setValue("ocr_vertical_text", checked)
                            }
                        }
                        SettingRow {
                            resetKey: "game_context_enabled"
                            resetTarget: "profile"
                            label: "Enable context & glossary"
                            description: "LLM context and terminology for this profile"
                            AppSwitch {
                                id: profileCtxSwitch
                                Accessible.name: "Enable context & glossary"
                                function syncChecked() { checked = !!App.profileEditor.effectiveValues.game_context_enabled }
                                Component.onCompleted: syncChecked()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileCtxSwitch.syncChecked() }
                                }
                                onToggled: App.profileEditor.setValue("game_context_enabled", checked)
                            }
                        }
                        SettingRow {
                            label: "Preset"
                            description: "Fill profile context from a template"
                            RowLayout {
                                spacing: 8
                                AppComboBox {
                                    id: profilePresetCombo
                                    Layout.preferredWidth: 190
                                    Accessible.name: "Profile context preset"
                                    model: App.contextPresets.map(function(p) { return p.name })
                                }
                                AppButton {
                                    text: "Apply"
                                    variant: "secondary"
                                    enabled: profilePresetCombo.currentIndex >= 0
                                             && profilePresetCombo.currentIndex < App.contextPresets.length
                                    onClicked: {
                                        var p = App.contextPresets[profilePresetCombo.currentIndex]
                                        if (p)
                                            App.applyContextPreset(p.id, "profile")
                                    }
                                }
                            }
                        }
                        RowLayout {
                            visible: !!App.profileEditor.effectiveValues.game_context_enabled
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
                                visible: !App.profileEditor.isInherited("game_context")
                                onClicked: App.profileEditor.resetValue("game_context")
                            }
                        }
                        AppTextArea {
                            id: profileContextField
                            visible: !!App.profileEditor.effectiveValues.game_context_enabled
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(88, contentHeight + topPadding + bottomPadding)
                            placeholderText: App.profileEditor.effectiveValues.game_context || "Genre, tone, setting, and translation rules for this profile"
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            Component.onCompleted: syncText(App.profileEditor.values.game_context || "", true)
                            Connections {
                                target: App.profileEditor
                                function onValuesChanged() {
                                    profileContextField.syncText(App.profileEditor.values.game_context || "", false)
                                }
                            }
                            Connections {
                                target: App
                                function onActiveProfileChanged() {
                                    profileContextField.syncText(App.profileEditor.values.game_context || "", true)
                                }
                            }
                            onTextChanged: {
                                if (activeFocus && text !== (App.profileEditor.values.game_context || ""))
                                    App.profileEditor.setValue("game_context", text)
                            }
                        }
                        Text {
                            visible: !!App.profileEditor.effectiveValues.game_context_enabled
                            text: "Profile glossary"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        AppTextArea {
                            id: profileGlossaryField
                            visible: !!App.profileEditor.effectiveValues.game_context_enabled
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(76, contentHeight + topPadding + bottomPadding)
                            placeholderText: "Source = Target"
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            Component.onCompleted: syncText(App.profileEditor.values.glossary_text || "", true)
                            Connections {
                                target: App.profileEditor
                                function onValuesChanged() {
                                    profileGlossaryField.syncText(App.profileEditor.values.glossary_text || "", false)
                                }
                            }
                            Connections {
                                target: App
                                function onActiveProfileChanged() {
                                    profileGlossaryField.syncText(App.profileEditor.values.glossary_text || "", true)
                                }
                            }
                            onTextChanged: {
                                if (activeFocus && text !== (App.profileEditor.values.glossary_text || ""))
                                    App.profileEditor.setValue("glossary_text", text)
                            }
                        }
}
