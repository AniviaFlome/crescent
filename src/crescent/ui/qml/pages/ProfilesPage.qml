import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

Item {
    id: page

    component NumericOverride: SettingRow {
        id: overrideRow
        required property string fieldKey
        property int minimum: 0
        property int maximum: 100
        property int increment: 1
        property int scaleFactor: 1
        property string unit: ""

        resetKey: fieldKey
        resetTarget: "profile"
        description: unit

        AppSpinBox {
            editable: true
            from: overrideRow.minimum
            to: overrideRow.maximum
            stepSize: overrideRow.increment
            value: Math.round(Number(App.profileEditor.effectiveValues[overrideRow.fieldKey])
                              * overrideRow.scaleFactor)
            textFromValue: function(value, locale) {
                return overrideRow.scaleFactor === 1 ? String(value)
                    : (value / overrideRow.scaleFactor).toFixed(overrideRow.scaleFactor === 100 ? 2 : 1)
            }
            valueFromText: function(text, locale) {
                return Math.round(Number(text) * overrideRow.scaleFactor)
            }
            onValueModified: App.profileEditor.setValue(overrideRow.fieldKey, value / overrideRow.scaleFactor)
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing16
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "Profiles"
            subtitle: App.profileEditor.dirty ? "Unsaved profile changes · Save to apply." : "Capture regions and per-game overrides."

            AppButton {
                text: "New profile"
                iconName: "plus"
                onClicked: newDialog.open()
            }
            AppButton {
                text: "Save profile"
                iconName: "check"
                variant: "primary"
                enabled: App.profileEditor.dirty
                onClicked: App.saveProfile()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.preferredWidth: page.width < 900 ? 200 : 240
                Layout.fillHeight: true
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 1
                border.color: Colors.colors.border

                ListView {
                    id: profilesList
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    spacing: 0
                    model: App.profiles
                    ScrollBar.vertical: AppScrollBar {}
                    property int dragFrom: -1
                    property bool suppressClick: false

                    delegate: ItemDelegate {
                        id: profileDelegate
                        width: ListView.view.width
                        height: 56
                        // Clear the overlay scrollbar thumb on the right.
                        leftPadding: 6
                        rightPadding: 12
                        hoverEnabled: true
                        onClicked: {
                            if (profilesList.suppressClick) {
                                profilesList.suppressClick = false
                                return
                            }
                            App.switchProfile(model.name)
                        }
                        Accessible.name: model.name + (model.active ? ", active profile" : "")

                        background: Rectangle {
                            radius: Colors.metrics.radiusSm
                            color: model.active ? Colors.colors.accentFaint
                                : (profileDelegate.hovered ? Colors.colors.cardHover : "transparent")
                            border.width: profileDelegate.activeFocus ? 1 : 0
                            border.color: Colors.colors.accent
                            Behavior on color {
                                ColorAnimation { duration: 120; easing.type: Easing.OutCubic }
                            }

                            Rectangle {
                                visible: model.active
                                width: 2
                                height: parent.height - 12
                                radius: 1
                                color: Colors.colors.accent
                                anchors.left: parent.left
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Rectangle {
                                anchors.bottom: parent.bottom
                                width: parent.width
                                height: 1
                                visible: !ListView.view || index < ListView.view.count - 1
                                color: Colors.colors.divider
                            }
                        }
                        contentItem: RowLayout {
                            spacing: 6
                            // Drag handle: press-drag-release to reorder.
                            // Single move on release keeps the C++ model in sync
                            // without destroying the delegate mid-drag.
                            Item {
                                Layout.preferredWidth: 20
                                Layout.fillHeight: true
                                IconImage {
                                    name: "grip-vertical"
                                    size: 14
                                    color: Colors.colors.textMuted
                                    anchors.centerIn: parent
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.OpenHandCursor
                                    preventStealing: true
                                    ToolTip.visible: containsMouse
                                    ToolTip.text: "Drag to reorder"
                                    ToolTip.delay: 500
                                    property bool held: false
                                    property bool moved: false
                                    onPressed: function(mouse) {
                                        held = true
                                        moved = false
                                        profilesList.interactive = false
                                        profilesList.dragFrom = index
                                        mouse.accepted = true
                                    }
                                    onPositionChanged: function(mouse) {
                                        if (!held) return
                                        if (Math.abs(mouse.y) > 40 || Math.abs(mouse.x) > 40)
                                            moved = true
                                    }
                                    onReleased: function(mouse) {
                                        var wasMoved = moved
                                        held = false
                                        moved = false
                                        profilesList.interactive = true
                                        if (!wasMoved) {
                                            profilesList.dragFrom = -1
                                            return
                                        }
                                        // Suppress the delegate click that would switch profile.
                                        profilesList.suppressClick = true
                                        var from = profilesList.dragFrom
                                        profilesList.dragFrom = -1
                                        if (from < 0) return
                                        var p = mapToItem(profilesList, mouse.x, mouse.y)
                                        var target = profilesList.indexAt(p.x, p.y)
                                        if (target < 0) {
                                            // indexAt misses the 2px spacing gaps: estimate from row height.
                                            var est = Math.floor((p.y - 8) / 68)
                                            target = Math.max(0, Math.min(profilesList.count - 1, est))
                                        }
                                        if (target >= 0 && target !== from)
                                            App.moveProfile(from, target)
                                    }
                                    onCanceled: {
                                        held = false
                                        moved = false
                                        profilesList.interactive = true
                                        profilesList.dragFrom = -1
                                    }
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 2
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    Text {
                                        text: model.name
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontBody
                                        font.weight: Font.Medium
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                    }
                                    StatusDot { state: model.active ? "active" : "idle" }
                                }
                                Text {
                                    text: model.regionText + " · " + model.langText
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                }
                            }
                        }
                    }
                }
            }

            ScrollView {
                id: detailScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                clip: true
                rightPadding: Colors.metrics.spacing12
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                ScrollBar.vertical: AppScrollBar {}

                ColumnLayout {
                    width: detailScroll.availableWidth
                    spacing: Colors.metrics.spacing16

                    Card {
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
                        Text {
                            text: "Region · " + App.profileEditor.regionText
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2
                            columnSpacing: Colors.metrics.spacing12
                            rowSpacing: Colors.metrics.spacing8
                            Repeater {
                                model: [
                                    { key: "region_x", label: "X position", min: -16384 },
                                    { key: "region_y", label: "Y position", min: -16384 },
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
                                        Layout.fillWidth: true
                                        editable: true
                                        from: modelData.min
                                        to: 16384
                                        value: App.profileEditor.values[modelData.key]
                                        Accessible.name: modelData.label
                                        onValueModified: App.profileEditor.setValue(modelData.key, value)
                                    }
                                }
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            AppButton {
                                text: "Pick region"
                                iconName: "crop"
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
                            description: "Auto guesses the language from the OCR text"
                            AppComboBox {
                                Layout.preferredWidth: 200
                                model: {
                                    var list = ["Auto"].concat(App.languages)
                                    var v = App.profileEditor.effectiveValues.src_lang
                                    if (v && v !== "auto" && list.indexOf(v) < 0)
                                        list.push(v)
                                    return list
                                }
                                currentIndex: {
                                    var v = App.profileEditor.effectiveValues.src_lang || "auto"
                                    if (v === "auto") return 0
                                    var i = model.indexOf(v)
                                    return i >= 0 ? i : 0
                                }
                                onActivated: App.profileEditor.setValue("src_lang",
                                    currentIndex === 0 ? "auto" : model[currentIndex])
                            }
                        }
                        SettingRow {
                            resetKey: "dst_lang"
                            resetTarget: "profile"
                            label: "Target language"
                            description: "Language shown on the overlay"
                            AppComboBox {
                                Layout.preferredWidth: 200
                                model: {
                                    var list = App.languages.slice()
                                    var v = App.profileEditor.effectiveValues.dst_lang
                                    if (v && list.indexOf(v) < 0)
                                        list.push(v)
                                    return list
                                }
                                currentIndex: Math.max(0,
                                    model.indexOf(App.profileEditor.effectiveValues.dst_lang || "English"))
                                onActivated: App.profileEditor.setValue("dst_lang", model[currentIndex])
                            }
                        }
                        SettingRow {
                            resetKey: "interval_ms"
                            resetTarget: "profile"
                            label: "Poll interval"
                            description: "Milliseconds between captures (Periodic mode)"
                            visible: App.profileEditor.effectiveValues.ocr_auto_mode === "period"
                            AppSpinBox {
                                editable: true
                                from: 100; to: 100000; stepSize: 100
                                suffix: " ms"
                                value: App.profileEditor.effectiveValues.interval_ms
                                onValueModified: App.profileEditor.setValue("interval_ms", value)
                            }
                        }
                        SettingRow {
                            resetKey: "ocr_auto_mode"
                            resetTarget: "profile"
                            label: "OCR trigger"
                            description: "Periodic polls the interval; analysis polls faster on change; trigger OCRs after a trigger once the frame settles"
                            AppComboBox {
                                Layout.preferredWidth: 180
                                model: ["period", "analysis", "trigger"]
                                displayFor: function(name) { return Labels.option(name) }
                                currentIndex: Math.max(0,
                                    model.indexOf(App.profileEditor.effectiveValues.ocr_auto_mode || "trigger"))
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
                                editable: true
                                from: 100; to: 1000; stepSize: 50
                                suffix: " ms"
                                value: App.profileEditor.effectiveValues.fast_tick_ms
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
                                editable: true
                                from: 0; to: 10000; stepSize: 100
                                suffix: " ms"
                                value: App.profileEditor.effectiveValues.ocr_trigger_delay_ms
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
                                editable: true
                                from: 50; to: 100; stepSize: 1
                                value: Math.round((App.profileEditor.effectiveValues.ocr_trigger_stable_similarity || 0.95) * 100)
                                onValueModified: App.profileEditor.setValue("ocr_trigger_stable_similarity", value / 100)
                            }
                        }
                        SettingRow {
                            resetKey: "ocr_text_diff"
                            resetTarget: "profile"
                            label: "Text difference"
                            description: "Skip results within this edit distance of the last line (0 = off)"
                            AppSpinBox {
                                editable: true
                                from: 0; to: 100000; stepSize: 1
                                value: App.profileEditor.effectiveValues.ocr_text_diff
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
                                onClicked: deleteDialog.open()
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: "Overlay overrides"
                        subtitle: "Each control changes only this profile; the ↻ icon reverts it to the default."

                        Repeater {
                            model: [
                                { key: "overlay_anchor", label: "Anchor", options: ["above", "below", "top", "bottom", "manual"] },
                                { key: "overlay_mode", label: "Mode", options: ["translation", "bilingual", "source"] },
                                { key: "overlay_font_weight", label: "Font weight", options: ["regular", "medium", "bold"] },
                                { key: "overlay_text_align", label: "Alignment", options: ["left", "center"] }
                            ]
                            SettingRow {
                                resetKey: modelData.key
                                resetTarget: "profile"
                                label: modelData.label
                                AppComboBox {
                                    Layout.preferredWidth: 200
                                    model: modelData.options
                                    displayFor: function(name) { return Labels.option(name) }
                                    currentIndex: Math.max(0,
                                        model.indexOf(App.profileEditor.effectiveValues[modelData.key]))
                                    onActivated: App.profileEditor.setValue(modelData.key, model[currentIndex])
                                }
                            }
                        }
                        Repeater {
                            model: [
                                { key: "overlay_offset_x", label: "Offset X", min: -2000, max: 2000, unit: "px" },
                                { key: "overlay_offset_y", label: "Offset Y", min: -2000, max: 2000, unit: "px" },
                                { key: "overlay_font_pt", label: "Font size", min: 8, max: 64, unit: "pt" },
                                { key: "overlay_max_width_pct", label: "Maximum width", min: 10, max: 100, unit: "%" },
                                { key: "overlay_max_lines", label: "Maximum lines", min: 1, max: 8, unit: "lines" },
                                { key: "overlay_plate_opacity", label: "Plate opacity", min: 0, max: 100, scale: 100, unit: "0–1" },
                                { key: "overlay_text_opacity", label: "Text opacity", min: 10, max: 100, scale: 100, unit: "0–1" },
                                { key: "overlay_src_opacity", label: "Source opacity", min: 10, max: 100, scale: 100, unit: "0–1" },
                                { key: "overlay_fade_ms", label: "Fade duration", min: 0, max: 1000, unit: "ms" },
                                { key: "overlay_auto_hide_s", label: "Auto-hide", min: 0, max: 600, scale: 10, unit: "seconds · 0 keeps visible" },
                                { key: "overlay_radius", label: "Corner radius", min: 0, max: 24, unit: "px" },
                                { key: "overlay_pad_x", label: "Horizontal padding", min: 0, max: 48, unit: "px" },
                                { key: "overlay_pad_y", label: "Vertical padding", min: 0, max: 48, unit: "px" },
                                { key: "overlay_line_height", label: "Line height", min: 100, max: 200, scale: 100, unit: "line spacing" }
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
                                { key: "overlay_text_color", label: "Text color" },
                                { key: "overlay_plate_color", label: "Plate color" },
                                { key: "overlay_src_color", label: "Source color" },
                                { key: "overlay_edge_color", label: "Edge color" },
                                { key: "overlay_font_family", label: "Font family" }
                            ]
                            SettingRow {
                                resetKey: modelData.key
                                resetTarget: "profile"
                                label: modelData.label
                                ProfileSettingField {
                                    Layout.preferredWidth: 200
                                    fieldKey: modelData.key
                                    trimmed: true
                                    placeholderText: App.profileEditor.effectiveValues[modelData.key] || "Theme default"
                                }
                            }
                        }
                        Repeater {
                            model: [
                                { key: "overlay_show_provider", label: "Provider tag" },
                                { key: "overlay_show_edges", label: "Plate edges" }
                            ]
                            SettingRow {
                                resetKey: modelData.key
                                resetTarget: "profile"
                                label: modelData.label
                                AppSwitch {
                                    checked: !!App.profileEditor.effectiveValues[modelData.key]
                                    onToggled: App.profileEditor.setValue(modelData.key, checked)
                                }
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: "Context, glossary & OCR overrides"
                        subtitle: "Optional per-profile overrides; leave inherited to follow global settings."

                        SettingRow {
                            resetKey: "ocr_color_mode"
                            resetTarget: "profile"
                            label: "OCR color filter"
                            AppComboBox {
                                Layout.preferredWidth: 200
                                model: ["gray", "color", "bright"]
                                displayFor: function(name) { return Labels.option(name) }
                                currentIndex: Math.max(0, model.indexOf(
                                    App.profileEditor.effectiveValues.ocr_color_mode || "gray"))
                                onActivated: App.profileEditor.setValue("ocr_color_mode", model[currentIndex])
                            }
                        }
                        SettingRow {
                            resetKey: "ocr_vertical_text"
                            resetTarget: "profile"
                            label: "Vertical text (RTL)"
                            AppSwitch {
                                checked: !!App.profileEditor.effectiveValues.ocr_vertical_text
                                onToggled: App.profileEditor.setValue("ocr_vertical_text", checked)
                            }
                        }
                        SettingRow {
                            resetKey: "game_context_enabled"
                            resetTarget: "profile"
                            label: "Enable context & glossary"
                            description: "Opt-in LLM hint and terminology table for this profile"
                            AppSwitch {
                                checked: !!App.profileEditor.effectiveValues.game_context_enabled
                                onToggled: App.profileEditor.setValue("game_context_enabled", checked)
                            }
                        }
                        SettingRow {
                            visible: !!App.profileEditor.effectiveValues.game_context_enabled
                            resetKey: "game_context"
                            resetTarget: "profile"
                            label: "Context"
                            ProfileSettingField {
                                Layout.preferredWidth: 260
                                fieldKey: "game_context"
                                placeholderText: App.profileEditor.effectiveValues.game_context || "e.g. Courtroom VN, RPG, action game…"
                            }
                        }
                        Text {
                            visible: !!App.profileEditor.effectiveValues.game_context_enabled
                            text: "Profile glossary (merged with global glossary · one 'Source = Target' per line)"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        TextArea {
                            id: profileGlossaryField
                            visible: !!App.profileEditor.effectiveValues.game_context_enabled
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(76, contentHeight + topPadding + bottomPadding)
                            text: App.profileEditor.values.glossary_text || ""
                            placeholderText: "Term = Translation"
                            wrapMode: TextArea.Wrap
                            color: Colors.colors.textPrimary
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            background: Rectangle {
                                radius: Colors.metrics.radiusSm
                                color: Colors.colors.inputBg
                                border.width: 1
                                border.color: profileGlossaryField.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
                            }
                            onTextChanged: {
                                if (text !== (App.profileEditor.values.glossary_text || ""))
                                    App.profileEditor.setValue("glossary_text", text)
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: "Game & hooks"
                        subtitle: "Game info is saved separately from the profile controls above."

                        SettingRow {
                            label: "Game exe"
                            AppTextField {
                                id: gameExeField
                                Layout.preferredWidth: 220
                                text: App.gameExe
                                placeholderText: "/path/to/game.exe or name"
                            }
                        }
                        Text {
                            text: "Notes"
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBody
                        }
                        TextArea {
                            id: gameNotesField
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(80, contentHeight + topPadding + bottomPadding)
                            text: App.gameNotes
                            placeholderText: "Memo for this profile"
                            wrapMode: TextArea.Wrap
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBody
                            background: Rectangle {
                                radius: Colors.metrics.radiusSm
                                color: Colors.colors.inputBg
                                border.width: 1
                                border.color: gameNotesField.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
                            }
                        }
                        Text {
                            text: "Hook codes · one H/R/E code per line (Textractor-style)"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        TextArea {
                            id: hookCodesField
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(80, contentHeight + topPadding + bottomPadding)
                            text: App.hookCodesText
                            placeholderText: "H1234..."
                            wrapMode: TextArea.Wrap
                            color: Colors.colors.textPrimary
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            background: Rectangle {
                                radius: Colors.metrics.radiusSm
                                color: Colors.colors.inputBg
                                border.width: 1
                                border.color: hookCodesField.activeFocus ? Colors.colors.accent : Colors.colors.inputBorder
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            AppButton {
                                text: "Save game info"
                                variant: "secondary"
                                onClicked: App.saveGameInfo(gameExeField.text, gameNotesField.text, hookCodesField.text)
                            }
                            AppButton {
                                text: "Processes"
                                variant: "ghost"
                                onClicked: App.refreshHookProcesses()
                            }
                            AppButton {
                                text: "Attach"
                                variant: "ghost"
                                enabled: gameExeField.text.trim().length > 0
                                onClicked: App.hookAttach(gameExeField.text)
                            }
                            AppButton {
                                text: "Detach"
                                variant: "ghost"
                                enabled: App.hookAttached
                                onClicked: App.hookDetach()
                            }
                        }
                        Text {
                            text: "Hook: " + App.hookStatusText + (App.hookProcesses.length > 0 ? " · " + App.hookProcesses.length + " processes" : "")
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        title: "Region preview"
                        subtitle: "Last captured frame · capture again after changing the region"
                        CapturePreview {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 170
                            sourceWidth: App.captureWidth
                            sourceHeight: App.captureHeight
                            boxes: App.ocrBoxes
                            showBoxes: App.settings.values.show_ocr_boxes
                            revision: App.lastCaptureRevision
                            placeholder: "No capture yet"
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: newDialog
        title: "New profile"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(380, page.width - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        onOpened: {
            newName.clear()
            newName.forceActiveFocus()
            standardButton(Dialog.Ok).enabled = false
        }
        contentItem: AppTextField {
            id: newName
            placeholderText: "Profile name"
            onTextChanged: {
                if (newDialog.visible)
                    newDialog.standardButton(Dialog.Ok).enabled = text.trim().length > 0
            }
            onAccepted: {
                if (text.trim().length > 0)
                    newDialog.accept()
            }
        }
        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.border
        }
        onAccepted: App.createProfile(newName.text.trim())
    }
    Dialog {
        id: deleteDialog
        title: "Delete profile?"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(380, page.width - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Text {
            text: "Delete '" + App.activeProfile + "'? This cannot be undone."
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontBody
            wrapMode: Text.Wrap
        }
        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.border
        }
        onAccepted: App.deleteProfile(App.activeProfile)
    }
}
