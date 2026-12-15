import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

ColumnLayout {
    id: root
    spacing: Colors.metrics.spacing12

    readonly property var scrollFlickable: overlayScroll.contentItem
    readonly property bool isInplace: App.settings.values.overlay_anchor === "inplace"

    property var overlayModes: ["translation", "bilingual", "source"]
    property var overlayAnchors: ["above", "below", "top", "bottom", "manual", "inplace"]
    property var inplaceBgModes: ["auto", "solid", "inpaint"]
    property var fontWeights: ["regular", "medium", "bold"]
    property var textAligns: ["left", "center"]

    // Real GTK/Qt overlays default to Mocha dark plate colors for game legibility.
    readonly property string defaultPlateHex: "#11111b"
    readonly property string defaultTextHex: "#cdd6f4"
    readonly property string defaultSrcHex: "#a6adc8"
    readonly property string defaultEdgeHex: "#cdd6f4"

    function colorOr(fallback, custom) {
        var c = (custom || "").toString().trim()
        // Matches overlay_layer.py / overlay.py (#RRGGBB) so preview stays truthful.
        return /^#[0-9a-f]{6}$/i.test(c) ? c : fallback
    }

    function applyPreset(name) {
        if (name === "minimal") {
            App.settings.setValue("overlay_anchor", "above")
            App.settings.setValue("overlay_plate_opacity", 0.62)
            App.settings.setValue("overlay_radius", 8)
            App.settings.setValue("overlay_show_edges", false)
            App.settings.setValue("overlay_text_align", "left")
            App.settings.setValue("overlay_pad_x", 14)
            App.settings.setValue("overlay_pad_y", 8)
        } else if (name === "cinema") {
            App.settings.setValue("overlay_anchor", "bottom")
            App.settings.setValue("overlay_plate_opacity", 0.78)
            App.settings.setValue("overlay_radius", 10)
            App.settings.setValue("overlay_show_edges", false)
            App.settings.setValue("overlay_text_align", "center")
            App.settings.setValue("overlay_pad_x", 20)
            App.settings.setValue("overlay_pad_y", 12)
        } else if (name === "contrast") {
            App.settings.setValue("overlay_anchor", "above")
            App.settings.setValue("overlay_plate_opacity", 0.94)
            App.settings.setValue("overlay_radius", 6)
            App.settings.setValue("overlay_show_edges", true)
            App.settings.setValue("overlay_font_weight", "bold")
            App.settings.setValue("overlay_text_align", "left")
        } else if (name === "inplace") {
            App.settings.setValue("overlay_anchor", "inplace")
            App.settings.setValue("overlay_inplace_bg", "auto")
            App.settings.setValue("overlay_inplace_match_font", true)
        }
    }

    // Pinned live preview + one-click presets
    Card {
        Layout.fillWidth: true
        Layout.rightMargin: Colors.metrics.spacing16
        padding: 12
        cardColor: Colors.colors.mantle

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Text {
                text: "Live preview"
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                font.weight: Font.DemiBold
                Layout.fillWidth: true
            }
            AppButton { text: "Minimal"; variant: "ghost"; compact: true; onClicked: root.applyPreset("minimal") }
            AppButton { text: "Cinema"; variant: "ghost"; compact: true; onClicked: root.applyPreset("cinema") }
            AppButton { text: "High contrast"; variant: "ghost"; compact: true; onClicked: root.applyPreset("contrast") }
            AppButton { text: "In-place"; variant: "ghost"; compact: true; onClicked: root.applyPreset("inplace") }
        }

        Rectangle {
            id: previewStage
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(112, Math.min(180, previewPlate.height + 24))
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
            readonly property color edgeTint: root.colorOr(
                root.defaultEdgeHex,
                App.settings.values.overlay_edge_color || App.settings.values.overlay_text_color)

            Text {
                id: previewSrcMeasure
                visible: false
                wrapMode: Text.NoWrap
                text: previewStage.previewSrcString
                font.family: App.settings.values.overlay_font_family || Colors.fontFamily
                font.pointSize: App.settings.values.overlay_mode === "source"
                    ? App.settings.values.overlay_font_pt
                    : Math.max(9, App.settings.values.overlay_font_pt - 4)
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
                    color: root.colorOr(root.defaultPlateHex, App.settings.values.overlay_plate_color)
                    opacity: App.settings.values.overlay_plate_opacity
                    border.width: App.settings.values.overlay_show_edges ? 1 : 0
                    border.color: Qt.rgba(previewStage.edgeTint.r, previewStage.edgeTint.g, previewStage.edgeTint.b, 0.35)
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
                        color: root.colorOr(root.defaultSrcHex, App.settings.values.overlay_src_color || App.settings.values.overlay_text_color)
                        opacity: App.settings.values.overlay_src_opacity
                        style: Text.Raised
                        styleColor: "#99000000"
                        font.family: App.settings.values.overlay_font_family || Colors.fontFamily
                        font.pointSize: App.settings.values.overlay_mode === "source" ? App.settings.values.overlay_font_pt : Math.max(9, App.settings.values.overlay_font_pt - 4)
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
                        color: root.colorOr(root.defaultTextHex, App.settings.values.overlay_text_color)
                        opacity: App.settings.values.overlay_text_opacity
                        style: Text.Raised
                        styleColor: "#99000000"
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
    }

    AppScrollView {
        id: overlayScroll
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        rightPadding: Colors.metrics.spacing16
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical: AppScrollBar {}

        ColumnLayout {
            width: overlayScroll.availableWidth
            spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: "In-Place (In-Game)"
            subtitle: "Replaces game text directly, matching font, color, and background"

            SettingRow {
                resetKey: "overlay_anchor"
                label: "Enable in-place mode"
                description: "Draw translations directly over original game text instead of a subtitle bar"
                AppSwitch {
                    checked: App.settings.values.overlay_anchor === "inplace"
                    onToggled: App.settings.setValue("overlay_anchor", checked ? "inplace" : "above")
                    Accessible.name: "Enable in-place mode"
                }
            }

            SettingRow {
                resetKey: "overlay_inplace_bg"
                label: "Background blend"
                description: "Auto uses solid match on boxes and smart inpaint on 3D scenes"
                SettingComboBox {
                    Layout.preferredWidth: 170
                    configKey: "overlay_inplace_bg"
                    model: root.inplaceBgModes
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "In-place background blend"
                }
            }

            SettingRow {
                resetKey: "overlay_inplace_match_font"
                label: "Match game font"
                description: "Auto-select sans, serif, condensed, sci-fi, or monospace archetype"
                SettingSwitch {
                    configKey: "overlay_inplace_match_font"
                    Accessible.name: "Match game font"
                }
            }

            SettingRow {
                resetKey: "overlay_inplace_hide_on_capture"
                label: "Hide during capture"
                description: "Briefly hides in-place overlay on monitor capture to avoid self-OCR"
                SettingSwitch {
                    configKey: "overlay_inplace_hide_on_capture"
                    Accessible.name: "Hide overlay during capture"
                }
            }

            SettingRow {
                resetKey: "ocr_filter_hud_noise"
                label: "Filter HUD noise"
                description: "Skip pure numbers, timers, and FPS counters"
                SettingSwitch {
                    configKey: "ocr_filter_hud_noise"
                    Accessible.name: "Filter HUD noise"
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Content"
            subtitle: "What the subtitle shows"

            SettingRow {
                resetKey: "overlay_mode"
                label: "Mode"
                description: "Translation only is the least intrusive"
                SettingComboBox {
                    Layout.preferredWidth: 170
                    configKey: "overlay_mode"
                    model: root.overlayModes
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Overlay mode"
                }
            }

            SettingRow {
                resetKey: "overlay_show_provider"
                label: "Show provider tag"
                description: "Prefix lines with [google], [deepl], …"
                SettingSwitch {
                    configKey: "overlay_show_provider"
                    Accessible.name: "Show provider tag"
                }
            }

            SettingRow {
                resetKey: "overlay_auto_hide_s"
                label: "Auto-hide"
                description: "Hide again after N seconds · 0 keeps it visible"
                SettingSpinBox {
                    configKey: "overlay_auto_hide_s"
                    from: 0; to: 600
                    scaleFactor: 10
                    Accessible.name: "Auto-hide"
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
            title: "Position"
            subtitle: (App.profileEditor.overrides.overlay_anchor
                       || App.profileEditor.overrides.overlay_offset_x
                       || App.profileEditor.overrides.overlay_offset_y)
                      ? ("Profile '" + App.activeProfile + "' overrides position — Move overlay edits that profile.")
                      : "Where the subtitle sits relative to the region"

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
                description: "Above / below follow the capture region; In-place replaces game text directly"
                SettingComboBox {
                    Layout.preferredWidth: 170
                    configKey: "overlay_anchor"
                    model: root.overlayAnchors
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Overlay anchor"
                }
            }

            SettingRow {
                resetKey: "overlay_offset_x"
                label: "Offset X"
                description: App.settings.values.overlay_anchor === "manual"
                             ? "Horizontal position from left edge in pixels"
                             : "Only used with Manual anchor (other anchors center horizontally)"
                SettingSpinBox {
                    configKey: "overlay_offset_x"
                    enabled: App.settings.values.overlay_anchor === "manual"
                    from: -2000; to: 2000
                    suffix: " px"
                    Accessible.name: "Offset X"
                }
            }

            SettingRow {
                resetKey: "overlay_offset_y"
                label: "Offset Y"
                description: "Vertical nudge in pixels"
                SettingSpinBox {
                    configKey: "overlay_offset_y"
                    from: -2000; to: 2000
                    suffix: " px"
                    Accessible.name: "Offset Y"
                }
            }

            SettingRow {
                resetKey: "overlay_max_width_pct"
                label: "Max width"
                description: "Percent of the monitor width"
                SettingSpinBox {
                    configKey: "overlay_max_width_pct"
                    from: 10; to: 100; stepSize: 5
                    suffix: "%"
                    Accessible.name: "Maximum width"
                }
            }

            SettingRow {
                resetKey: "overlay_max_lines"
                label: "Max lines"
                SettingSpinBox {
                    configKey: "overlay_max_lines"
                    from: 1; to: 8
                    Accessible.name: "Maximum lines"
                }
            }

            SettingRow {
                resetKey: "overlay_monitor"
                label: "Monitor"
                description: "Auto follows the capture region"
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "overlay_monitor"
                    fallbackValue: "auto"
                    model: {
                        var list = (App.monitorNames || ["auto"]).slice()
                        var v = App.settings.values.overlay_monitor
                        if (v && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    displayFor: function(name) {
                        return String(name || "").toLowerCase() === "auto" ? "Auto" : name
                    }
                    Accessible.name: "Overlay monitor"
                }
            }

            SettingRow {
                resetKey: "overlay_fade_ms"
                label: "Fade"
                description: "Crossfade duration, 0 disables animation"
                RowLayout {
                    spacing: 8
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_fade_ms"
                        from: 0; to: 1000; stepSize: 10
                        Accessible.name: "Fade duration"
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
                SettingSpinBox {
                    configKey: "overlay_font_pt"
                    from: 8; to: 64
                    suffix: " pt"
                    Accessible.name: "Overlay font size"
                }
            }

            SettingRow {
                resetKey: "overlay_font_family"
                label: "Font family"
                description: "Empty uses the UI font"
                SettingComboBox {
                    Layout.preferredWidth: 200
                    configKey: "overlay_font_family"
                    firstItemIsEmpty: true
                    model: {
                        var list = ["UI font (default)", "Inter", "Noto Sans", "DejaVu Sans",
                                    "JetBrains Mono", "Noto Sans Mono", "monospace", "serif"]
                        var v = App.settings.values.overlay_font_family || ""
                        if (v && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    displayFor: function(name) {
                        if (name === "monospace") return "Monospace"
                        if (name === "serif") return "Serif"
                        return name
                    }
                    Accessible.name: "Overlay font family"
                }
            }

            SettingRow {
                resetKey: "overlay_font_weight"
                label: "Font weight"
                SettingComboBox {
                    Layout.preferredWidth: 150
                    configKey: "overlay_font_weight"
                    model: root.fontWeights
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Overlay font weight"
                }
            }

            SettingRow {
                resetKey: "overlay_text_align"
                label: "Alignment"
                SettingComboBox {
                    Layout.preferredWidth: 150
                    configKey: "overlay_text_align"
                    model: root.textAligns
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: "Overlay text alignment"
                }
            }

            SettingRow {
                resetKey: "overlay_line_height"
                label: "Line height"
                description: "Spacing between wrapped lines"
                RowLayout {
                    spacing: 8
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_line_height"
                        fallbackValue: 1.25
                        decimals: 2
                        from: 1.0; to: 2.0; stepSize: 0.05
                        Accessible.name: "Line height"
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
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_text_opacity"
                        fallbackValue: 1.0
                        decimals: 2
                        from: 0.1; to: 1; stepSize: 0.01
                        Accessible.name: "Text opacity"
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
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_src_opacity"
                        fallbackValue: 0.85
                        decimals: 2
                        from: 0.1; to: 1; stepSize: 0.01
                        Accessible.name: "Source opacity"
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
            subtitle: "Empty uses dark Mocha subtitle defaults (#RRGGBB)"

            SettingRow {
                resetKey: "overlay_text_color"
                label: "Text"
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_text_color"
                    trimmed: true
                    placeholderText: "#cdd6f4"
                    Accessible.name: "Overlay text color"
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
                    Accessible.name: "Overlay source color"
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
                    Accessible.name: "Overlay plate color"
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
                    Accessible.name: "Overlay edge color"
                }
            }

            SettingRow {
                resetKey: "overlay_plate_opacity"
                label: "Plate opacity"
                RowLayout {
                    spacing: 8
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_plate_opacity"
                        fallbackValue: 0.72
                        decimals: 2
                        from: 0; to: 1; stepSize: 0.01
                        Accessible.name: "Plate opacity"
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
                SettingSpinBox {
                    configKey: "overlay_radius"
                    from: 0; to: 24
                    suffix: " px"
                    Accessible.name: "Corner radius"
                }
            }

            SettingRow {
                resetKey: "overlay_pad_x"
                label: "Padding"
                description: "Horizontal × vertical"
                RowLayout {
                    spacing: 6
                    SettingSpinBox {
                        configKey: "overlay_pad_x"
                        from: 0; to: 48
                        suffix: " px"
                        Accessible.name: "Horizontal padding"
                    }
                    Text {
                        text: "×"
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontBody
                    }
                    SettingSpinBox {
                        configKey: "overlay_pad_y"
                        from: 0; to: 48
                        suffix: " px"
                        Accessible.name: "Vertical padding"
                    }
                }
            }

            SettingRow {
                resetKey: "overlay_show_edges"
                label: "Show edges"
                description: "Outline the subtitle plate"
                SettingSwitch {
                    configKey: "overlay_show_edges"
                    Accessible.name: "Show plate edges"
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
                SettingSwitch {
                    configKey: "overlay_show_region_edges"
                    Accessible.name: "Show picked capture area"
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
                    Accessible.name: "Region edge color"
                }
            }

            SettingRow {
                resetKey: "overlay_region_edge_width"
                label: "Edge width"
                description: "Thickness in pixels"
                SettingSpinBox {
                    configKey: "overlay_region_edge_width"
                    fallbackValue: 2
                    from: 1; to: 20
                    suffix: " px"
                    Accessible.name: "Region edge width"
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
                SettingSwitch {
                    configKey: "overlay_click_through"
                    Accessible.name: "Click-through"
                }
            }

            SettingRow {
                resetKey: "overlay_hide_on_blur"
                label: "Hide while configuring"
                description: "Hide while Crescent itself is focused"
                SettingSwitch {
                    configKey: "overlay_hide_on_blur"
                    Accessible.name: "Hide while configuring"
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
        }
    }
}
