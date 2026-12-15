import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "Labels.js" as Labels

Card {
    id: root
    objectName: "profileBasicsCard"
    signal deleteRequested()

    Layout.fillWidth: true
    title: "Profile"
    subtitle: App.activeProfile

                        SettingRow {
                            label: "Name"
                            description: "Renames the profile file"
                            AppTextField {
                                Layout.preferredWidth: 200
                                text: App.profileEditor.values.name
                                onEditingFinished: {
                                    App.renameProfile(App.activeProfile, text.trim())
                                    text = Qt.binding(function() { return App.profileEditor.values.name })
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Text {
                                text: "Region · " + App.profileEditor.regionText
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                wrapMode: Text.Wrap
                                Layout.fillWidth: true
                            }
                            Badge {
                                visible: App.regionWindowLocal
                                text: "Window-local"
                                tone: "info"
                            }
                            Badge {
                                visible: App.regionStale
                                text: "Stale"
                                tone: "warning"
                            }
                            Badge {
                                visible: App.extraRegionCount > 0
                                text: "+" + App.extraRegionCount + " extra"
                                tone: "muted"
                            }
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 4
                            columnSpacing: Colors.metrics.spacing8
                            rowSpacing: Colors.metrics.spacing8
                            Repeater {
                                model: [
                                    { key: "region_x", label: "X", min: -16384 },
                                    { key: "region_y", label: "Y", min: -16384 },
                                    { key: "region_w", label: "Width", min: 0 },
                                    { key: "region_h", label: "Height", min: 0 }
                                ]
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 4
                                    Text {
                                        text: modelData.label + " (px)"
                                        color: Colors.colors.textSecondary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                    }
                                    AppSpinBox {
                                        id: regionSpin
                                        Layout.fillWidth: true
                                        editable: true
                                        from: modelData.min
                                        to: 16384
                                        Accessible.name: modelData.label
                                        function syncValue() {
                                            value = Number(App.profileEditor.values[modelData.key] || 0)
                                        }
                                        Component.onCompleted: syncValue()
                                        Connections {
                                            target: App.profileEditor
                                            function onValuesChanged() { regionSpin.syncValue() }
                                        }
                                        onValueModified: App.profileEditor.setValue(modelData.key, value)
                                    }
                                }
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            AppButton {
                                text: App.regionStale ? "Fix region" : "Pick region"
                                iconName: "crop"
                                variant: App.regionStale ? "primary" : "secondary"
                                onClicked: App.pickRegion()
                            }
                            AppButton {
                                text: "Auto-detect"
                                iconName: "crosshair"
                                onClicked: App.autoDetectRegion()
                            }
                        }
                        SettingRow {
                            resetKey: "src_lang"
                            resetTarget: "profile"
                            label: "Source language"
                            description: "Not set or Auto guesses from the OCR text when Auto-detect is enabled"
                            AppComboBox {
                                id: profileSrcLangCombo
                                Layout.preferredWidth: 200
                                Accessible.name: "Source language"
                                model: {
                                    var list = ["Not set", "Auto"].concat(App.languages)
                                    var v = App.profileEditor.effectiveValues.src_lang || ""
                                    if (v && v.toLowerCase() !== "auto" && list.indexOf(v) < 0)
                                        list.push(v)
                                    return list
                                }
                                function syncIndex() {
                                    var v = App.profileEditor.effectiveValues.src_lang || ""
                                    if (!v)
                                        currentIndex = 0
                                    else if (v.toLowerCase() === "auto")
                                        currentIndex = 1
                                    else
                                        currentIndex = Math.max(0, model.indexOf(v))
                                }
                                Component.onCompleted: syncIndex()
                                onModelChanged: syncIndex()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileSrcLangCombo.syncIndex() }
                                }
                                onActivated: App.profileEditor.setValue("src_lang",
                                    currentIndex === 0 ? "" : (currentIndex === 1 ? "auto" : model[currentIndex]))
                            }
                        }
                        SettingRow {
                            resetKey: "dst_lang"
                            resetTarget: "profile"
                            label: "Target language"
                            description: "Language shown on the overlay"
                            AppComboBox {
                                id: profileDstLangCombo
                                Layout.preferredWidth: 200
                                Accessible.name: "Target language"
                                model: {
                                    var list = ["Not set"].concat(App.languages)
                                    var v = App.profileEditor.effectiveValues.dst_lang || ""
                                    if (v && list.indexOf(v) < 0)
                                        list.push(v)
                                    return list
                                }
                                function syncIndex() {
                                    var v = App.profileEditor.effectiveValues.dst_lang || ""
                                    currentIndex = !v ? 0 : Math.max(0, model.indexOf(v))
                                }
                                Component.onCompleted: syncIndex()
                                onModelChanged: syncIndex()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileDstLangCombo.syncIndex() }
                                }
                                onActivated: App.profileEditor.setValue("dst_lang",
                                    currentIndex === 0 ? "" : model[currentIndex])
                            }
                        }
                        SettingRow {
                            resetKey: "interval_ms"
                            resetTarget: "profile"
                            label: "Poll interval"
                            description: "Milliseconds between captures (Periodic mode, or Analysis without pinned portal)"
                            visible: App.profileEditor.effectiveValues.ocr_auto_mode === "period"
                                     || (App.profileEditor.effectiveValues.ocr_auto_mode === "analysis" && !App.portalPinned)
                            AppSpinBox {
                                id: profileIntervalSpin
                                editable: true
                                from: 100; to: 100000; stepSize: 100
                                suffix: " ms"
                                Accessible.name: "Poll interval"
                                function syncValue() { value = Number(App.profileEditor.effectiveValues.interval_ms || 1000) }
                                Component.onCompleted: syncValue()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileIntervalSpin.syncValue() }
                                }
                                onValueModified: App.profileEditor.setValue("interval_ms", value)
                            }
                        }
                        SettingRow {
                            resetKey: "ocr_auto_mode"
                            resetTarget: "profile"
                            label: "OCR trigger"
                            description: "Periodic polls the interval; analysis polls faster on change; trigger OCRs after a trigger once the frame settles"
                            AppComboBox {
                                id: profileAutoModeCombo
                                Layout.preferredWidth: 220
                                Accessible.name: "OCR trigger"
                                model: ["period", "analysis", "trigger"]
                                displayFor: function(name) { return Labels.option(name) }
                                function syncIndex() {
                                    currentIndex = Math.max(0, model.indexOf(App.profileEditor.effectiveValues.ocr_auto_mode || "trigger"))
                                }
                                Component.onCompleted: syncIndex()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileAutoModeCombo.syncIndex() }
                                }
                                onActivated: App.profileEditor.setValue("ocr_auto_mode", model[currentIndex])
                            }
                        }
                        SettingRow {
                            resetKey: "fast_tick_ms"
                            resetTarget: "profile"
                            label: "Settle poll"
                            description: "Milliseconds between frame checks in analysis and trigger modes"
                            visible: App.profileEditor.effectiveValues.ocr_auto_mode !== "period"
                            AppSpinBox {
                                id: profileFastTickSpin
                                editable: true
                                from: 100; to: 2000; stepSize: 50
                                suffix: " ms"
                                Accessible.name: "Settle poll"
                                function syncValue() { value = Number(App.profileEditor.effectiveValues.fast_tick_ms || 200) }
                                Component.onCompleted: syncValue()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileFastTickSpin.syncValue() }
                                }
                                onValueModified: App.profileEditor.setValue("fast_tick_ms", value)
                            }
                        }
                        SettingRow {
                            resetKey: "ocr_trigger_delay_ms"
                            resetTarget: "profile"
                            label: "Trigger delay"
                            description: "Wait after the trigger before stability checks"
                            visible: App.profileEditor.effectiveValues.ocr_auto_mode === "trigger"
                            AppSpinBox {
                                id: profileTriggerDelaySpin
                                editable: true
                                from: 0; to: 10000; stepSize: 100
                                suffix: " ms"
                                Accessible.name: "Trigger delay"
                                function syncValue() { value = Number(App.profileEditor.effectiveValues.ocr_trigger_delay_ms || 0) }
                                Component.onCompleted: syncValue()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileTriggerDelaySpin.syncValue() }
                                }
                                onValueModified: App.profileEditor.setValue("ocr_trigger_delay_ms", value)
                            }
                        }
                        SettingRow {
                            resetKey: "ocr_trigger_stable_similarity"
                            resetTarget: "profile"
                            label: "Stable threshold"
                            description: "How alike two frames must be to count as stopped changing"
                            visible: App.profileEditor.effectiveValues.ocr_auto_mode === "trigger"
                            AppSpinBox {
                                id: profileStableSimSpin
                                editable: true
                                from: 50; to: 100; stepSize: 1
                                suffix: "%"
                                Accessible.name: "Stable threshold"
                                function syncValue() {
                                    var raw = App.profileEditor.effectiveValues.ocr_trigger_stable_similarity
                                    value = Math.round((raw !== undefined ? Number(raw) : 0.95) * 100)
                                }
                                Component.onCompleted: syncValue()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileStableSimSpin.syncValue() }
                                }
                                onValueModified: App.profileEditor.setValue("ocr_trigger_stable_similarity", value / 100)
                            }
                        }
                        SettingRow {
                            resetKey: "ocr_text_diff"
                            resetTarget: "profile"
                            label: "Text difference"
                            description: "Skip results within this edit distance of the last line (0 = off)"
                            AppSpinBox {
                                id: profileTextDiffSpin
                                editable: true
                                from: 0; to: 100000; stepSize: 1
                                Accessible.name: "Text difference"
                                function syncValue() { value = Number(App.profileEditor.effectiveValues.ocr_text_diff || 0) }
                                Component.onCompleted: syncValue()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileTextDiffSpin.syncValue() }
                                }
                                onValueModified: App.profileEditor.setValue("ocr_text_diff", value)
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            AppButton {
                                text: "Duplicate"
                                iconName: "copy"
                                variant: "secondary"
                                onClicked: App.duplicateProfile(App.activeProfile)
                            }
                            AppButton {
                                text: "Delete"
                                iconName: "trash-2"
                                variant: "danger"
                                enabled: App.profiles.names.length > 1
                                onClicked: root.deleteRequested()
                            }
                        }
}
