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
                text: qsTr("Live preview")
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                font.weight: Font.DemiBold
                Layout.fillWidth: true
            }
            AppButton { text: qsTr("Minimal"); variant: "ghost"; compact: true; onClicked: root.applyPreset("minimal") }
            AppButton { text: qsTr("Cinema"); variant: "ghost"; compact: true; onClicked: root.applyPreset("cinema") }
            AppButton { text: qsTr("High contrast"); variant: "ghost"; compact: true; onClicked: root.applyPreset("contrast") }
            AppButton { text: qsTr("In-place"); variant: "ghost"; compact: true; onClicked: root.applyPreset("inplace") }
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
            title: qsTr("In-Place (In-Game)")
            subtitle: qsTr("Replaces game text directly, matching font, color, and background")

            SettingRow {
                resetKey: "overlay_anchor"
                label: qsTr("Enable in-place mode")
                description: qsTr("Draw translations directly over original game text instead of a subtitle bar")
                AppSwitch {
                    checked: App.settings.values.overlay_anchor === "inplace"
                    onToggled: App.settings.setValue("overlay_anchor", checked ? "inplace" : "above")
                    Accessible.name: qsTr("Enable in-place mode")
                }
            }

            SettingRow {
                resetKey: "overlay_inplace_bg"
                label: qsTr("Background blend")
                description: qsTr("Auto uses solid match on boxes and smart inpaint on 3D scenes")
                SettingComboBox {
                    Layout.preferredWidth: 170
                    configKey: "overlay_inplace_bg"
                    model: root.inplaceBgModes
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("In-place background blend")
                }
            }

            SettingRow {
                resetKey: "overlay_inplace_match_font"
                label: qsTr("Match game font")
                description: qsTr("Auto-select sans, serif, condensed, sci-fi, or monospace archetype")
                SettingSwitch {
                    configKey: "overlay_inplace_match_font"
                    Accessible.name: qsTr("Match game font")
                }
            }

            SettingRow {
                resetKey: "overlay_inplace_hide_on_capture"
                label: qsTr("Hide during capture")
                description: qsTr("Briefly hides in-place overlay on monitor capture to avoid self-OCR")
                SettingSwitch {
                    configKey: "overlay_inplace_hide_on_capture"
                    Accessible.name: qsTr("Hide overlay during capture")
                }
            }

            SettingRow {
                resetKey: "ocr_filter_hud_noise"
                label: qsTr("Filter HUD noise")
                description: qsTr("Skip pure numbers, timers, and FPS counters")
                SettingSwitch {
                    configKey: "ocr_filter_hud_noise"
                    Accessible.name: qsTr("Filter HUD noise")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Content")
            subtitle: qsTr("What the subtitle shows")

            SettingRow {
                resetKey: "overlay_mode"
                label: qsTr("Mode")
                description: qsTr("Translation only is the least intrusive")
                SettingComboBox {
                    Layout.preferredWidth: 170
                    configKey: "overlay_mode"
                    model: root.overlayModes
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Overlay mode")
                }
            }

            SettingRow {
                resetKey: "overlay_show_provider"
                label: qsTr("Show provider tag")
                description: qsTr("Prefix lines with [google], [deepl], …")
                SettingSwitch {
                    configKey: "overlay_show_provider"
                    Accessible.name: qsTr("Show provider tag")
                }
            }

            SettingRow {
                resetKey: "overlay_auto_hide_s"
                label: qsTr("Auto-hide")
                description: qsTr("Hide again after N seconds · 0 keeps it visible")
                SettingSpinBox {
                    configKey: "overlay_auto_hide_s"
                    from: 0; to: 600
                    scaleFactor: 10
                    Accessible.name: qsTr("Auto-hide")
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
            title: qsTr("Position")
            subtitle: (App.profileEditor.overrides.overlay_anchor
                       || App.profileEditor.overrides.overlay_offset_x
                       || App.profileEditor.overrides.overlay_offset_y)
                      ? (qsTr("Profile '") + App.activeProfile + qsTr("' overrides position — Move overlay edits that profile."))
                      : qsTr("Where the subtitle sits relative to the region")

            SettingRow {
                label: qsTr("Move with mouse")
                description: qsTr("Drag the whole plate; numbers stay in sync")
                AppButton {
                    text: qsTr("Move overlay…")
                    iconName: "crosshair"
                    onClicked: App.pickOverlayPosition()
                }
            }

            SettingRow {
                resetKey: "overlay_anchor"
                label: qsTr("Anchor")
                description: qsTr("Above / below follow the capture region; In-place replaces game text directly")
                SettingComboBox {
                    Layout.preferredWidth: 170
                    configKey: "overlay_anchor"
                    model: root.overlayAnchors
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Overlay anchor")
                }
            }

            SettingRow {
                resetKey: "overlay_offset_x"
                label: qsTr("Offset X")
                description: App.settings.values.overlay_anchor === "manual"
                             ? qsTr("Horizontal position from left edge in pixels")
                             : qsTr("Only used with Manual anchor (other anchors center horizontally)")
                SettingSpinBox {
                    configKey: "overlay_offset_x"
                    enabled: App.settings.values.overlay_anchor === "manual"
                    from: -2000; to: 2000
                    suffix: " px"
                    Accessible.name: qsTr("Offset X")
                }
            }

            SettingRow {
                resetKey: "overlay_offset_y"
                label: qsTr("Offset Y")
                description: qsTr("Vertical nudge in pixels")
                SettingSpinBox {
                    configKey: "overlay_offset_y"
                    from: -2000; to: 2000
                    suffix: " px"
                    Accessible.name: qsTr("Offset Y")
                }
            }

            SettingRow {
                resetKey: "overlay_max_width_pct"
                label: qsTr("Max width")
                description: qsTr("Percent of the monitor width")
                SettingSpinBox {
                    configKey: "overlay_max_width_pct"
                    from: 10; to: 100; stepSize: 5
                    suffix: "%"
                    Accessible.name: qsTr("Maximum width")
                }
            }

            SettingRow {
                resetKey: "overlay_max_lines"
                label: qsTr("Max lines")
                SettingSpinBox {
                    configKey: "overlay_max_lines"
                    from: 1; to: 8
                    Accessible.name: qsTr("Maximum lines")
                }
            }

            SettingRow {
                resetKey: "overlay_monitor"
                label: qsTr("Monitor")
                description: qsTr("Auto follows the capture region")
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
                        return String(name || "").toLowerCase() === "auto" ? qsTr("Auto") : name
                    }
                    Accessible.name: qsTr("Overlay monitor")
                }
            }

            SettingRow {
                resetKey: "overlay_fade_ms"
                label: qsTr("Fade")
                description: qsTr("Crossfade duration, 0 disables animation")
                RowLayout {
                    spacing: 8
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_fade_ms"
                        from: 0; to: 1000; stepSize: 10
                        Accessible.name: qsTr("Fade duration")
                    }
                    Text {
                        text: App.settings.values.overlay_fade_ms + qsTr(" ms")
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
            title: qsTr("Text")

            SettingRow {
                resetKey: "overlay_font_pt"
                label: qsTr("Font size")
                SettingSpinBox {
                    configKey: "overlay_font_pt"
                    from: 8; to: 64
                    suffix: " pt"
                    Accessible.name: qsTr("Overlay font size")
                }
            }

            SettingRow {
                resetKey: "overlay_font_family"
                label: qsTr("Font family")
                description: qsTr("Empty uses the UI font")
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
                        if (name === "monospace") return qsTr("Monospace")
                        if (name === "serif") return qsTr("Serif")
                        return name
                    }
                    Accessible.name: qsTr("Overlay font family")
                }
            }

            SettingRow {
                resetKey: "overlay_font_weight"
                label: qsTr("Font weight")
                SettingComboBox {
                    Layout.preferredWidth: 150
                    configKey: "overlay_font_weight"
                    model: root.fontWeights
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Overlay font weight")
                }
            }

            SettingRow {
                resetKey: "overlay_text_align"
                label: qsTr("Alignment")
                SettingComboBox {
                    Layout.preferredWidth: 150
                    configKey: "overlay_text_align"
                    model: root.textAligns
                    displayFor: function(name) { return Labels.option(name) }
                    Accessible.name: qsTr("Overlay text alignment")
                }
            }

            SettingRow {
                resetKey: "overlay_line_height"
                label: qsTr("Line height")
                description: qsTr("Spacing between wrapped lines")
                RowLayout {
                    spacing: 8
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_line_height"
                        fallbackValue: 1.25
                        decimals: 2
                        from: 1.0; to: 2.0; stepSize: 0.05
                        Accessible.name: qsTr("Line height")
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
                label: qsTr("Text opacity")
                RowLayout {
                    spacing: 8
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_text_opacity"
                        fallbackValue: 1.0
                        decimals: 2
                        from: 0.1; to: 1; stepSize: 0.01
                        Accessible.name: qsTr("Text opacity")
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
                label: qsTr("Source opacity")
                description: qsTr("Original line in bilingual mode")
                RowLayout {
                    spacing: 8
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_src_opacity"
                        fallbackValue: 0.85
                        decimals: 2
                        from: 0.1; to: 1; stepSize: 0.01
                        Accessible.name: qsTr("Source opacity")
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
            title: qsTr("Colors")
            subtitle: qsTr("Empty uses dark Mocha subtitle defaults (#RRGGBB)")

            SettingRow {
                resetKey: "overlay_text_color"
                label: qsTr("Text")
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_text_color"
                    trimmed: true
                    placeholderText: qsTr("#cdd6f4")
                    Accessible.name: qsTr("Overlay text color")
                }
            }

            SettingRow {
                resetKey: "overlay_src_color"
                label: qsTr("Source")
                description: qsTr("Original line; falls back to Text")
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_src_color"
                    trimmed: true
                    placeholderText: qsTr("#a6adc8")
                    Accessible.name: qsTr("Overlay source color")
                }
            }

            SettingRow {
                resetKey: "overlay_plate_color"
                label: qsTr("Plate")
                description: qsTr("Background behind the subtitle")
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_plate_color"
                    trimmed: true
                    placeholderText: qsTr("#11111b")
                    Accessible.name: qsTr("Overlay plate color")
                }
            }

            SettingRow {
                resetKey: "overlay_edge_color"
                label: qsTr("Edge")
                description: qsTr("Outline color when edges are on")
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_edge_color"
                    trimmed: true
                    placeholderText: qsTr("#cdd6f4")
                    Accessible.name: qsTr("Overlay edge color")
                }
            }

            SettingRow {
                resetKey: "overlay_plate_opacity"
                label: qsTr("Plate opacity")
                RowLayout {
                    spacing: 8
                    SettingSlider {
                        Layout.preferredWidth: 180
                        configKey: "overlay_plate_opacity"
                        fallbackValue: 0.72
                        decimals: 2
                        from: 0; to: 1; stepSize: 0.01
                        Accessible.name: qsTr("Plate opacity")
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
                label: qsTr("Corner radius")
                SettingSpinBox {
                    configKey: "overlay_radius"
                    from: 0; to: 24
                    suffix: " px"
                    Accessible.name: qsTr("Corner radius")
                }
            }

            SettingRow {
                resetKey: "overlay_pad_x"
                label: qsTr("Padding")
                description: qsTr("Horizontal × vertical")
                RowLayout {
                    spacing: 6
                    SettingSpinBox {
                        configKey: "overlay_pad_x"
                        from: 0; to: 48
                        suffix: " px"
                        Accessible.name: qsTr("Horizontal padding")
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
                        Accessible.name: qsTr("Vertical padding")
                    }
                }
            }

            SettingRow {
                resetKey: "overlay_show_edges"
                label: qsTr("Show edges")
                description: qsTr("Outline the subtitle plate")
                SettingSwitch {
                    configKey: "overlay_show_edges"
                    Accessible.name: qsTr("Show plate edges")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Region edges")
            subtitle: qsTr("Outline the picked capture area on screen")

            SettingRow {
                resetKey: "overlay_show_region_edges"
                label: qsTr("Show picked area")
                description: qsTr("Draw edges around the capture region (screen regions only — a pinned window has no on-screen position)")
                SettingSwitch {
                    configKey: "overlay_show_region_edges"
                    Accessible.name: qsTr("Show picked capture area")
                }
            }

            SettingRow {
                resetKey: "overlay_region_edge_color"
                label: qsTr("Edge color")
                description: qsTr("Empty means #cba6f7")
                SettingTextField {
                    Layout.preferredWidth: 160
                    configKey: "overlay_region_edge_color"
                    trimmed: true
                    placeholderText: qsTr("#cba6f7")
                    Accessible.name: qsTr("Region edge color")
                }
            }

            SettingRow {
                resetKey: "overlay_region_edge_width"
                label: qsTr("Edge width")
                description: qsTr("Thickness in pixels")
                SettingSpinBox {
                    configKey: "overlay_region_edge_width"
                    fallbackValue: 2
                    from: 1; to: 20
                    suffix: " px"
                    Accessible.name: qsTr("Region edge width")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Behavior")

            SettingRow {
                resetKey: "overlay_click_through"
                label: qsTr("Click-through")
                description: qsTr("Never swallow game clicks")
                SettingSwitch {
                    configKey: "overlay_click_through"
                    Accessible.name: qsTr("Click-through")
                }
            }

            SettingRow {
                resetKey: "overlay_hide_on_blur"
                label: qsTr("Hide while configuring")
                description: qsTr("Hide while Crescent itself is focused")
                SettingSwitch {
                    configKey: "overlay_hide_on_blur"
                    Accessible.name: qsTr("Hide while configuring")
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
        }
    }
}
