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

    property var overlayModes: ["translation", "bilingual", "source"]
    property var overlayAnchors: ["above", "below", "top", "bottom", "manual"]
    property var fontWeights: ["regular", "medium", "bold"]
    property var textAligns: ["left", "center"]

    function colorOr(fallback, custom) {
        var c = (custom || "").toString().trim()
        // Keep incomplete color edits from producing invalid-color QML warnings.
        return /^#(?:[0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(c) ? c : fallback
    }

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: "Content"
            subtitle: "What the subtitle shows"

            SettingRow {
                resetKey: "overlay_mode"
                label: "Mode"
                description: "Translation only is the least intrusive"
                AppComboBox {
                    Layout.preferredWidth: 170
                    model: root.overlayModes
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.overlay_mode))
                    onActivated: App.settings.setValue("overlay_mode", model[currentIndex])
                }
            }

            SettingRow {
                resetKey: "overlay_show_provider"
                label: "Show provider tag"
                description: "Prefix lines with [google], [deepl], …"
                AppSwitch {
                    checked: App.settings.values.overlay_show_provider
                    onToggled: App.settings.setValue("overlay_show_provider", checked)
                }
            }

            SettingRow {
                resetKey: "overlay_auto_hide_s"
                label: "Auto-hide"
                description: "Hide again after N seconds · 0 keeps it visible"
                AppSpinBox {
                    from: 0; to: 60
                    suffix: " s"
                    value: Math.round(Number(App.settings.values.overlay_auto_hide_s) || 0)
                    onValueModified: App.settings.setValue("overlay_auto_hide_s", value)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Position"
            subtitle: "Where the subtitle sits relative to the region"

            SettingRow {
                label: "Move with mouse"
                description: "Drag the whole plate; numbers stay in sync"
                AppButton {
                    text: "Move overlay…"
                    iconName: "crosshair"
                    onClicked: App.pickOverlayPosition()
                }
            }

            SettingRow {
                resetKey: "overlay_anchor"
                label: "Anchor"
                description: "Above / below follow the capture region"
                AppComboBox {
                    Layout.preferredWidth: 170
                    model: root.overlayAnchors
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.overlay_anchor))
                    onActivated: App.settings.setValue("overlay_anchor", model[currentIndex])
                }
            }

            SettingRow {
                resetKey: "overlay_offset_x"
                label: "Offset X"
                description: "Horizontal nudge in pixels"
                AppSpinBox {
                    from: -2000; to: 2000
                    suffix: " px"
                    value: App.settings.values.overlay_offset_x
                    onValueModified: App.settings.setValue("overlay_offset_x", value)
                }
            }

            SettingRow {
                resetKey: "overlay_offset_y"
                label: "Offset Y"
                description: "Vertical nudge in pixels"
                AppSpinBox {
                    from: -2000; to: 2000
                    suffix: " px"
                    value: App.settings.values.overlay_offset_y
                    onValueModified: App.settings.setValue("overlay_offset_y", value)
                }
            }

            SettingRow {
                resetKey: "overlay_max_width_pct"
                label: "Max width"
                description: "Percent of the monitor width"
                AppSpinBox {
                    from: 20; to: 100; stepSize: 5
                    suffix: "%"
                    value: App.settings.values.overlay_max_width_pct
                    onValueModified: App.settings.setValue("overlay_max_width_pct", value)
                }
            }

            SettingRow {
                resetKey: "overlay_max_lines"
                label: "Max lines"
                AppSpinBox {
                    from: 1; to: 8
                    value: App.settings.values.overlay_max_lines
                    onValueModified: App.settings.setValue("overlay_max_lines", value)
                }
            }

            SettingRow {
                resetKey: "overlay_monitor"
                label: "Monitor"
                description: "Auto follows the capture region"
                AppComboBox {
                    Layout.preferredWidth: 200
                    model: App.monitorNames
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.overlay_monitor))
                    onActivated: App.settings.setValue("overlay_monitor", model[currentIndex])
                }
            }

            SettingRow {
                resetKey: "overlay_fade_ms"
                label: "Fade"
                description: "Crossfade duration, 0 disables animation"
                RowLayout {
                    spacing: 8
                    AppSlider {
                        Layout.preferredWidth: 180
                        from: 0; to: 500; stepSize: 10
                        value: App.settings.values.overlay_fade_ms
                        onMoved: App.settings.setValue("overlay_fade_ms", Math.round(value))
                    }
                    Text {
                        text: App.settings.values.overlay_fade_ms + " ms"
                        color: Colors.colors.textSecondary
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        Layout.preferredWidth: 52
                    }
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Text"

            SettingRow {
                resetKey: "overlay_font_pt"
                label: "Font size"
                AppSpinBox {
                    from: 8; to: 48
                    suffix: " pt"
                    value: App.settings.values.overlay_font_pt
                    onValueModified: App.settings.setValue("overlay_font_pt", value)
                }
            }

            SettingRow {
                resetKey: "overlay_font_family"
                label: "Font family"
                description: "Empty uses the UI font"
                AppComboBox {
                    Layout.preferredWidth: 200
                    model: ["UI font (default)", "Inter", "Noto Sans", "DejaVu Sans", "JetBrains Mono", "Noto Sans Mono", "monospace", "serif"]
                    displayFor: function(name) {
                        if (name === "monospace") return "Monospace"
                        if (name === "serif") return "Serif"
                        return name
                    }
                    currentIndex: {
                        var v = App.settings.values.overlay_font_family || ""
                        if (!v) return 0
                        var i = model.indexOf(v)
                        return i >= 0 ? i : 0
                    }
                    onActivated: App.settings.setValue("overlay_font_family", currentIndex === 0 ? "" : model[currentIndex])
                }
            }

            SettingRow {
                resetKey: "overlay_font_weight"
                label: "Font weight"
                AppComboBox {
                    Layout.preferredWidth: 150
                    model: root.fontWeights
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.overlay_font_weight))
                    onActivated: App.settings.setValue("overlay_font_weight", model[currentIndex])
                }
            }

            SettingRow {
                resetKey: "overlay_text_align"
                label: "Alignment"
                AppComboBox {
                    Layout.preferredWidth: 150
                    model: root.textAligns
                    displayFor: function(name) { return Labels.option(name) }
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.overlay_text_align))
                    onActivated: App.settings.setValue("overlay_text_align", model[currentIndex])
                }
            }

            SettingRow {
                resetKey: "overlay_line_height"
                label: "Line height"
                description: "Spacing between wrapped lines"
                RowLayout {
                    spacing: 8
                    AppSlider {
                        Layout.preferredWidth: 180
                        from: 1.0; to: 2.0; stepSize: 0.05
                        value: Number(App.settings.values.overlay_line_height) || 1.25
                        onMoved: App.settings.setValue("overlay_line_height", Math.round(value * 100) / 100)
                    }
                    Text {
                        text: Number(App.settings.values.overlay_line_height).toFixed(2)
                        color: Colors.colors.textSecondary
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        Layout.preferredWidth: 36
                    }
                }
            }

            SettingRow {
                resetKey: "overlay_text_opacity"
                label: "Text opacity"
                RowLayout {
                    spacing: 8
                    AppSlider {
                        Layout.preferredWidth: 180
                        from: 0.1; to: 1; stepSize: 0.01
                        value: App.settings.values.overlay_text_opacity
                        onMoved: App.settings.setValue("overlay_text_opacity", Math.round(value * 100) / 100)
                    }
                    Text {
                        text: Math.round(App.settings.values.overlay_text_opacity * 100) + "%"
                        color: Colors.colors.textSecondary
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        Layout.preferredWidth: 40
                    }
                }
            }

            SettingRow {
                resetKey: "overlay_src_opacity"
                label: "Source opacity"
                description: "Original line in bilingual mode"
                RowLayout {
                    spacing: 8
                    AppSlider {
                        Layout.preferredWidth: 180
                        from: 0.1; to: 1; stepSize: 0.01
                        value: App.settings.values.overlay_src_opacity
                        onMoved: App.settings.setValue("overlay_src_opacity", Math.round(value * 100) / 100)
                    }
                    Text {
                        text: Math.round(App.settings.values.overlay_src_opacity * 100) + "%"
                        color: Colors.colors.textSecondary
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        Layout.preferredWidth: 40
                    }
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Colors"
            subtitle: "Empty means theme default"

            SettingRow {
                resetKey: "overlay_text_color"
                label: "Text"
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_text_color"
                    trimmed: true
                    placeholderText: "#cdd6f4"
                }
            }

            SettingRow {
                resetKey: "overlay_src_color"
                label: "Source"
                description: "Original line; falls back to Text"
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_src_color"
                    trimmed: true
                    placeholderText: "#a6adc8"
                }
            }

            SettingRow {
                resetKey: "overlay_plate_color"
                label: "Plate"
                description: "Background behind the subtitle"
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_plate_color"
                    trimmed: true
                    placeholderText: "#11111b"
                }
            }

            SettingRow {
                resetKey: "overlay_edge_color"
                label: "Edge"
                description: "Outline color when edges are on"
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_edge_color"
                    trimmed: true
                    placeholderText: "#cdd6f4"
                }
            }

            SettingRow {
                resetKey: "overlay_plate_opacity"
                label: "Plate opacity"
                RowLayout {
                    spacing: 8
                    AppSlider {
                        Layout.preferredWidth: 180
                        from: 0; to: 1; stepSize: 0.01
                        value: App.settings.values.overlay_plate_opacity
                        onMoved: App.settings.setValue("overlay_plate_opacity", Math.round(value * 100) / 100)
                    }
                    Text {
                        text: Math.round(App.settings.values.overlay_plate_opacity * 100) + "%"
                        color: Colors.colors.textSecondary
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        Layout.preferredWidth: 40
                    }
                }
            }

            SettingRow {
                resetKey: "overlay_radius"
                label: "Corner radius"
                AppSpinBox {
                    from: 0; to: 24
                    suffix: " px"
                    value: App.settings.values.overlay_radius
                    onValueModified: App.settings.setValue("overlay_radius", value)
                }
            }

            SettingRow {
                resetKey: "overlay_pad_x"
                label: "Padding"
                description: "Horizontal × vertical"
                RowLayout {
                    spacing: 6
                    AppSpinBox {
                        from: 0; to: 48
                        value: App.settings.values.overlay_pad_x
                        onValueModified: App.settings.setValue("overlay_pad_x", value)
                    }
                    Text {
                        text: "×"
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontBody
                    }
                    AppSpinBox {
                        from: 0; to: 48
                        suffix: " px"
                        value: App.settings.values.overlay_pad_y
                        onValueModified: App.settings.setValue("overlay_pad_y", value)
                    }
                }
            }

            SettingRow {
                resetKey: "overlay_show_edges"
                label: "Show edges"
                description: "Outline the subtitle plate"
                AppSwitch {
                    checked: App.settings.values.overlay_show_edges
                    onToggled: App.settings.setValue("overlay_show_edges", checked)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Region edges"
            subtitle: "Outline the picked capture area on screen"

            SettingRow {
                resetKey: "overlay_show_region_edges"
                label: "Show picked area"
                description: "Draw edges around the capture region (screen regions only — a pinned window has no on-screen position)"
                AppSwitch {
                    checked: App.settings.values.overlay_show_region_edges
                    onToggled: App.settings.setValue("overlay_show_region_edges", checked)
                }
            }

            SettingRow {
                resetKey: "overlay_region_edge_color"
                label: "Edge color"
                description: "Empty means #cba6f7"
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_region_edge_color"
                    trimmed: true
                    placeholderText: "#cba6f7"
                }
            }

            SettingRow {
                resetKey: "overlay_region_edge_width"
                label: "Edge width"
                description: "Thickness in pixels"
                AppSpinBox {
                    from: 1; to: 20
                    suffix: " px"
                    value: Number(App.settings.values.overlay_region_edge_width) || 2
                    onValueModified: App.settings.setValue("overlay_region_edge_width", value)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Behavior"

            SettingRow {
                resetKey: "overlay_click_through"
                label: "Click-through"
                description: "Never swallow game clicks"
                AppSwitch {
                    checked: App.settings.values.overlay_click_through
                    onToggled: App.settings.setValue("overlay_click_through", checked)
                }
            }

            SettingRow {
                resetKey: "overlay_hide_on_blur"
                label: "Hide while configuring"
                description: "Hide while Crescent itself is focused"
                AppSwitch {
                    checked: App.settings.values.overlay_hide_on_blur
                    onToggled: App.settings.setValue("overlay_hide_on_blur", checked)
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Preview"
            subtitle: "Approximate; per-profile overrides apply on top of these"

            Rectangle {
                id: previewStage
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(180, previewPlate.height + 24)
                clip: true
                color: Colors.colors.base
                radius: Colors.metrics.radiusSm
                border.width: 1
                border.color: Colors.colors.border

                readonly property real padX: Number(App.settings.values.overlay_pad_x) || 0
                readonly property real padY: Number(App.settings.values.overlay_pad_y) || 0
                readonly property real maxPlateWidth: Math.max(1, Math.min(width - 40, 440))
                readonly property real maxTextWidth: Math.max(1, maxPlateWidth - 2 * padX)
                readonly property string previewSrcString: App.lastSrc || "異議あり！"
                readonly property string previewDstString: (App.settings.values.overlay_show_provider
                    ? "[" + (App.lastProvider || "google") + "] " : "")
                    + (App.lastDst || "Objection!")
                readonly property real measuredTextWidth: Math.max(
                    App.settings.values.overlay_mode !== "translation" ? previewSrcMeasure.implicitWidth : 0,
                    App.settings.values.overlay_mode !== "source" ? previewDstMeasure.implicitWidth : 0)
                readonly property real contentWidth: Math.max(1, Math.min(maxTextWidth, Math.ceil(measuredTextWidth)))

                Text {
                    id: previewSrcMeasure
                    visible: false
                    wrapMode: Text.NoWrap
                    text: previewStage.previewSrcString
                    font.family: App.settings.values.overlay_font_family || Colors.fontFamily
                    font.pointSize: App.settings.values.overlay_mode === "source"
                        ? App.settings.values.overlay_font_pt
                        : Math.max(8, App.settings.values.overlay_font_pt * 0.75)
                    font.weight: App.settings.values.overlay_font_weight === "bold"
                        ? Font.Bold : (App.settings.values.overlay_font_weight === "regular" ? Font.Normal : Font.Medium)
                }

                Text {
                    id: previewDstMeasure
                    visible: false
                    wrapMode: Text.NoWrap
                    text: previewStage.previewDstString
                    font.family: App.settings.values.overlay_font_family || Colors.fontFamily
                    font.pointSize: App.settings.values.overlay_font_pt
                    font.weight: App.settings.values.overlay_font_weight === "bold"
                        ? Font.Bold : (App.settings.values.overlay_font_weight === "regular" ? Font.Normal : Font.Medium)
                }

                Item {
                    id: previewPlate
                    objectName: "overlayPreviewPlate"
                    anchors.centerIn: parent
                    width: previewStage.contentWidth + 2 * previewStage.padX
                    height: previewContent.implicitHeight + 2 * previewStage.padY

                    Rectangle {
                        anchors.fill: parent
                        radius: App.settings.values.overlay_radius
                        color: root.colorOr(Colors.colors.overlayPlate, App.settings.values.overlay_plate_color)
                        opacity: App.settings.values.overlay_plate_opacity
                        border.width: App.settings.values.overlay_show_edges ? 1 : 0
                        border.color: root.colorOr(Colors.colors.overlayText, App.settings.values.overlay_edge_color)
                    }
                    Column {
                        id: previewContent
                        x: previewStage.padX
                        y: previewStage.padY
                        width: previewStage.contentWidth
                        spacing: 2

                        Text {
                            objectName: "overlayPreviewSrc"
                            width: parent.width
                            visible: App.settings.values.overlay_mode !== "translation"
                            horizontalAlignment: App.settings.values.overlay_text_align === "center" ? Text.AlignHCenter : Text.AlignLeft
                            text: previewStage.previewSrcString
                            color: root.colorOr(Colors.colors.textSecondary, App.settings.values.overlay_src_color || App.settings.values.overlay_text_color)
                            opacity: App.settings.values.overlay_src_opacity
                            font.family: App.settings.values.overlay_font_family || Colors.fontFamily
                            font.pointSize: App.settings.values.overlay_mode === "source" ? App.settings.values.overlay_font_pt : Math.max(8, App.settings.values.overlay_font_pt * 0.75)
                            wrapMode: Text.Wrap
                            maximumLineCount: App.settings.values.overlay_max_lines
                            lineHeight: Number(App.settings.values.overlay_line_height)
                            font.weight: App.settings.values.overlay_font_weight === "bold" ? Font.Bold : (App.settings.values.overlay_font_weight === "regular" ? Font.Normal : Font.Medium)
                            elide: Text.ElideRight
                        }
                        Text {
                            objectName: "overlayPreviewDst"
                            width: parent.width
                            visible: App.settings.values.overlay_mode !== "source"
                            horizontalAlignment: App.settings.values.overlay_text_align === "center" ? Text.AlignHCenter : Text.AlignLeft
                            text: previewStage.previewDstString
                            color: root.colorOr(Colors.colors.overlayText, App.settings.values.overlay_text_color)
                            opacity: App.settings.values.overlay_text_opacity
                            font.family: App.settings.values.overlay_font_family || Colors.fontFamily
                            font.pointSize: App.settings.values.overlay_font_pt
                            wrapMode: Text.Wrap
                            maximumLineCount: App.settings.values.overlay_max_lines
                            lineHeight: Number(App.settings.values.overlay_line_height)
                            font.weight: App.settings.values.overlay_font_weight === "bold" ? Font.Bold : (App.settings.values.overlay_font_weight === "regular" ? Font.Normal : Font.Medium)
                            elide: Text.ElideRight
                        }
                    }
                }
            }

            Text {
                text: "Profiles can override mode, font, size, colors, shape and timing per game."
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
