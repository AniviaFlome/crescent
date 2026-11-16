import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

ScrollView {
    id: root
    clip: true
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        width: root.width - 16
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: "Mode"
            subtitle: "What the subtitle shows"

            SettingRow {
                label: "Content"
                description: "Translation only is the least intrusive"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["translation", "bilingual", "source"]
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.overlay_mode))
                    onActivated: App.settings.setValue("overlay_mode", model[currentIndex])
                }
            }

            SettingRow {
                label: "Anchor"
                description: "Where the subtitle sits relative to the region"
                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["above", "below", "top", "bottom", "manual"]
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.overlay_anchor))
                    onActivated: App.settings.setValue("overlay_anchor", model[currentIndex])
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Geometry"

            SettingRow {
                label: "Offset"
                description: "Fine-tune the subtitle position"
                RowLayout {
                    spacing: 6
                    AppSpinBox {
                        from: -2000; to: 2000
                        value: App.settings.values.overlay_offset_x
                        onValueModified: App.settings.setValue("overlay_offset_x", value)
                    }
                    AppSpinBox {
                        from: -2000; to: 2000
                        value: App.settings.values.overlay_offset_y
                        onValueModified: App.settings.setValue("overlay_offset_y", value)
                    }
                }
            }

            SettingRow {
                label: "Max width"
                description: "Percent of the monitor width"
                AppSpinBox {
                    from: 20; to: 100; stepSize: 5
                    value: App.settings.values.overlay_max_width_pct
                    onValueModified: App.settings.setValue("overlay_max_width_pct", value)
                }
            }

            SettingRow {
                label: "Max lines"
                AppSpinBox {
                    from: 1; to: 8
                    value: App.settings.values.overlay_max_lines
                    onValueModified: App.settings.setValue("overlay_max_lines", value)
                }
            }

            SettingRow {
                label: "Font size"
                description: "Points"
                AppSpinBox {
                    from: 8; to: 32
                    value: App.settings.values.overlay_font_pt
                    onValueModified: App.settings.setValue("overlay_font_pt", value)
                }
            }

            SettingRow {
                label: "Monitor"
                description: "auto follows the capture region"
                AppTextField {
                    Layout.preferredWidth: 160
                    text: App.settings.values.overlay_monitor
                    onEditingFinished: App.settings.setValue("overlay_monitor", text)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Appearance"

            SettingRow {
                label: "Plate opacity"
                description: "Background behind the subtitle"
                AppSlider {
                    Layout.preferredWidth: 220
                    from: 0; to: 1; stepSize: 0.01
                    value: App.settings.values.overlay_plate_opacity
                    onMoved: App.settings.setValue("overlay_plate_opacity", value)
                }
            }

            SettingRow {
                label: "Text opacity"
                AppSlider {
                    Layout.preferredWidth: 220
                    from: 0.5; to: 1; stepSize: 0.01
                    value: App.settings.values.overlay_text_opacity
                    onMoved: App.settings.setValue("overlay_text_opacity", value)
                }
            }

            SettingRow {
                label: "Click-through"
                description: "Never swallow game clicks"
                AppSwitch {
                    checked: App.settings.values.overlay_click_through
                    onToggled: App.settings.setValue("overlay_click_through", checked)
                }
            }

            SettingRow {
                label: "Show edges"
                description: "Outline the subtitle plate"
                AppSwitch {
                    checked: App.settings.values.overlay_show_edges
                    onToggled: App.settings.setValue("overlay_show_edges", checked)
                }
            }

            SettingRow {
                label: "Hide when unfocused"
                description: "Hide the subtitle when the game loses focus"
                AppSwitch {
                    checked: App.settings.values.overlay_hide_on_blur
                    onToggled: App.settings.setValue("overlay_hide_on_blur", checked)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Preview"
            subtitle: "Approximate; the real overlay uses the same tokens"

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 130
                color: Colors.colors.base
                radius: Colors.metrics.radiusSm
                border.width: 1
                border.color: Colors.colors.border

                Rectangle {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 40, 440)
                    height: Math.min(parent.height - 24, 84)
                    radius: 8
                    color: Colors.colors.overlayPlate
                    opacity: App.settings.values.overlay_plate_opacity
                    border.width: App.settings.values.overlay_show_edges ? 1 : 0
                    border.color: Colors.colors.overlayText

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 2

                        Text {
                            visible: App.settings.values.overlay_mode !== "translation"
                            text: App.lastSrc || "異議あり！"
                            color: Colors.colors.overlayText
                            opacity: 0.75
                            font.family: Colors.fontFamily
                            font.pixelSize: Math.max(10, App.settings.values.overlay_font_pt * 0.75)
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                        Text {
                            text: App.lastDst || "Objection!"
                            color: Colors.colors.overlayText
                            opacity: App.settings.values.overlay_text_opacity
                            font.family: Colors.fontFamily
                            font.pixelSize: App.settings.values.overlay_font_pt
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
