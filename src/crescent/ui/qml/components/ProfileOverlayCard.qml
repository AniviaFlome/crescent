import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "Labels.js" as Labels

Card {
    id: root
    objectName: "profileOverlayCard"

    Layout.fillWidth: true
    title: qsTr("Overlay overrides")
    subtitle: qsTr("Each control changes only this profile; the ↻ icon reverts it to the default.")

                        Repeater {
                            model: [
                                { key: "overlay_anchor", label: qsTr("Anchor"), options: ["above", "below", "top", "bottom", "manual", "inplace"] },
                                { key: "overlay_mode", label: qsTr("Mode"), options: ["translation", "bilingual", "source"] },
                                { key: "overlay_font_weight", label: qsTr("Font weight"), options: ["regular", "medium", "bold"] },
                                { key: "overlay_text_align", label: qsTr("Alignment"), options: ["left", "center"] }
                            ]
                            SettingRow {
                                resetKey: modelData.key
                                resetTarget: "profile"
                                label: modelData.label
                                AppComboBox {
                                    id: ovCombo
                                    Layout.preferredWidth: 200
                                    Accessible.name: modelData.label
                                    model: modelData.options
                                    displayFor: function(name) { return Labels.option(name) }
                                    function syncIndex() {
                                        currentIndex = Math.max(0, model.indexOf(App.profileEditor.effectiveValues[modelData.key]))
                                    }
                                    Component.onCompleted: syncIndex()
                                    Connections {
                                        target: App.profileEditor
                                        function onValuesChanged() { ovCombo.syncIndex() }
                                    }
                                    onActivated: App.profileEditor.setValue(modelData.key, model[currentIndex])
                                }
                            }
                        }
                        Repeater {
                            model: [
                                { key: "overlay_offset_x", label: qsTr("Offset X"), min: -2000, max: 2000, unit: "px" },
                                { key: "overlay_offset_y", label: qsTr("Offset Y"), min: -2000, max: 2000, unit: "px" },
                                { key: "overlay_font_pt", label: qsTr("Font size"), min: 8, max: 64, unit: "pt" },
                                { key: "overlay_max_width_pct", label: qsTr("Maximum width"), min: 10, max: 100, unit: "%" },
                                { key: "overlay_max_lines", label: qsTr("Maximum lines"), min: 1, max: 8, unit: "lines" },
                                { key: "overlay_plate_opacity", label: qsTr("Plate opacity"), min: 0, max: 100, scale: 100, unit: "0–1" },
                                { key: "overlay_text_opacity", label: qsTr("Text opacity"), min: 10, max: 100, scale: 100, unit: "0–1" },
                                { key: "overlay_src_opacity", label: qsTr("Source opacity"), min: 10, max: 100, scale: 100, unit: "0–1" },
                                { key: "overlay_fade_ms", label: qsTr("Fade duration"), min: 0, max: 1000, unit: "ms" },
                                { key: "overlay_auto_hide_s", label: qsTr("Auto-hide"), min: 0, max: 600, scale: 10, unit: "seconds · 0 keeps visible" },
                                { key: "overlay_radius", label: qsTr("Corner radius"), min: 0, max: 24, unit: "px" },
                                { key: "overlay_pad_x", label: qsTr("Horizontal padding"), min: 0, max: 48, unit: "px" },
                                { key: "overlay_pad_y", label: qsTr("Vertical padding"), min: 0, max: 48, unit: "px" },
                                { key: "overlay_line_height", label: qsTr("Line height"), min: 100, max: 200, scale: 100, unit: "line spacing" }
                            ]
                            NumericOverride {
                                required property var modelData
                                label: modelData.label
                                fieldKey: modelData.key
                                minimum: modelData.min
                                maximum: modelData.max
                                scaleFactor: modelData.scale || 1
                                unit: modelData.unit
                            }
                        }
                        Repeater {
                            model: [
                                { key: "overlay_text_color", label: qsTr("Text color") },
                                { key: "overlay_plate_color", label: qsTr("Plate color") },
                                { key: "overlay_src_color", label: qsTr("Source color") },
                                { key: "overlay_edge_color", label: qsTr("Edge color") },
                                { key: "overlay_font_family", label: qsTr("Font family") }
                            ]
                            SettingRow {
                                resetKey: modelData.key
                                resetTarget: "profile"
                                label: modelData.label
                                ProfileSettingField {
                                    Layout.preferredWidth: 200
                                    fieldKey: modelData.key
                                    trimmed: true
                                    placeholderText: App.profileEditor.effectiveValues[modelData.key] || qsTr("Theme default")
                                }
                            }
                        }
                        Repeater {
                            model: [
                                { key: "overlay_show_provider", label: qsTr("Provider tag") },
                                { key: "overlay_show_edges", label: qsTr("Plate edges") }
                            ]
                            SettingRow {
                                resetKey: modelData.key
                                resetTarget: "profile"
                                label: modelData.label
                                AppSwitch {
                                    id: ovSwitch
                                    Accessible.name: modelData.label
                                    function syncChecked() { checked = !!App.profileEditor.effectiveValues[modelData.key] }
                                    Component.onCompleted: syncChecked()
                                    Connections {
                                        target: App.profileEditor
                                        function onValuesChanged() { ovSwitch.syncChecked() }
                                    }
                                    onToggled: App.profileEditor.setValue(modelData.key, checked)
                                }
                            }
                        }
}
