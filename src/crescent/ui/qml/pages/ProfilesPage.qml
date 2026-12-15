import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../components/Labels.js" as Labels

Item {
    id: page
    property int activeTab: 0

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
            id: overrideSpin
            editable: true
            from: overrideRow.minimum
            to: overrideRow.maximum
            stepSize: overrideRow.increment
            Accessible.name: overrideRow.label
            function syncValue() {
                var raw = Number(App.profileEditor.effectiveValues[overrideRow.fieldKey])
                if (isFinite(raw))
                    value = Math.round(raw * overrideRow.scaleFactor)
            }
            Component.onCompleted: syncValue()
            Connections {
                target: App.profileEditor
                function onValuesChanged() { overrideSpin.syncValue() }
            }
            textFromValue: function(value, locale) {
                return overrideRow.scaleFactor === 1 ? String(value)
                    : (value / overrideRow.scaleFactor).toFixed(overrideRow.scaleFactor === 100 ? 2 : 1)
            }
            valueFromText: function(text, locale) {
                var cleaned = String(text).replace(/[^\d.-]/g, "")
                if (cleaned === "" || cleaned === "-" || cleaned === "." || cleaned === "-.")
                    return value
                var n = Number(cleaned)
                return isFinite(n) ? Math.round(n * overrideRow.scaleFactor) : value
            }
            onValueModified: App.profileEditor.setValue(overrideRow.fieldKey, value / overrideRow.scaleFactor)
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: Colors.metrics.spacing16
        anchors.topMargin: Colors.metrics.spacing16
        anchors.bottomMargin: Colors.metrics.spacing16
        anchors.rightMargin: 0
        spacing: Colors.metrics.spacing16

        PageHeader {
            Layout.rightMargin: Colors.metrics.spacing16
            title: "Profiles"
            subtitle: "Capture regions and per-game overrides."

            AppButton {
                text: "New profile"
                iconName: "plus"
                onClicked: newDialog.open()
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
                border.width: 0

                ListView {
                    id: profilesList
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    spacing: 0
                    focus: true
                    activeFocusOnTab: true
                    model: App.profiles
                    ScrollBar.vertical: AppScrollBar {}
                    property int dragFrom: -1

                    function syncCurrentToActive() {
                        var names = App.profiles.names || []
                        var idx = names.indexOf(App.activeProfile)
                        if (idx >= 0)
                            currentIndex = idx
                    }
                    Component.onCompleted: syncCurrentToActive()
                    Connections {
                        target: App
                        function onStateChanged() { profilesList.syncCurrentToActive() }
                    }
                    Keys.onUpPressed: {
                        if (currentIndex > 0)
                            currentIndex--
                    }
                    Keys.onDownPressed: {
                        if (currentIndex < count - 1)
                            currentIndex++
                    }
                    Keys.onReturnPressed: {
                        var names = App.profiles.names || []
                        if (currentIndex >= 0 && currentIndex < names.length)
                            App.switchProfile(names[currentIndex])
                    }
                    Keys.onEnterPressed: {
                        var names = App.profiles.names || []
                        if (currentIndex >= 0 && currentIndex < names.length)
                            App.switchProfile(names[currentIndex])
                    }

                    delegate: ItemDelegate {
                        id: profileDelegate
                        width: ListView.view.width
                        height: 56
                        // Clear the overlay scrollbar thumb on the right.
                        leftPadding: 6
                        rightPadding: 12
                        hoverEnabled: true
                        onClicked: App.switchProfile(model.name)
                        Accessible.name: model.name + (model.active ? ", active profile" : "")

                        background: Rectangle {
                            radius: Colors.metrics.radiusSm
                            color: model.active ? Colors.colors.accentFaint
                                : (profileDelegate.hovered || (ListView.view && ListView.view.currentIndex === index)
                                   ? Colors.colors.cardHover : "transparent")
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
                                    cursorShape: held ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                                    preventStealing: true
                                    ToolTip.visible: containsMouse && !held
                                    ToolTip.text: "Drag to reorder"
                                    ToolTip.delay: 500
                                    property bool held: false
                                    property bool moved: false
                                    property real startY: 0
                                    onPressed: function(mouse) {
                                        held = true
                                        moved = false
                                        startY = mouse.y
                                        profilesList.interactive = false
                                        profilesList.dragFrom = index
                                        mouse.accepted = true
                                    }
                                    onPositionChanged: function(mouse) {
                                        if (!held) return
                                        if (Math.abs(mouse.y - startY) > 6)
                                            moved = true
                                    }
                                    onReleased: function(mouse) {
                                        var wasMoved = moved
                                        held = false
                                        moved = false
                                        profilesList.interactive = true
                                        var from = profilesList.dragFrom
                                        profilesList.dragFrom = -1
                                        if (!wasMoved || from < 0)
                                            return
                                        var p = mapToItem(profilesList, mouse.x, mouse.y)
                                        var cx = Math.max(1, Math.min(profilesList.width - 1, profilesList.width / 2))
                                        var target = profilesList.indexAt(cx, p.y + profilesList.contentY)
                                        if (target < 0) {
                                            var est = Math.floor((p.y + profilesList.contentY) / 56)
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
                                    Badge {
                                        visible: !model.valid
                                        text: "No region"
                                        tone: "warning"
                                    }
                                    StatusDot { state: model.active ? "active" : "idle" }
                                }
                                Text {
                                    text: model.langText + " · " + model.regionText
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

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                spacing: Colors.metrics.spacing12

                // 4 focused sub-tabs for the active profile
                RowLayout {
                    Layout.fillWidth: true
                    Layout.rightMargin: Colors.metrics.spacing16
                    spacing: 4

                    Repeater {
                        model: ["Capture & Region", "Overlay", "OCR & Glossary", "Game & Hooks"]
                        AbstractButton {
                            id: subTab
                            required property int index
                            required property string modelData
                            readonly property bool selected: page.activeTab === index
                            implicitWidth: subTabLabel.implicitWidth + 20
                            implicitHeight: 30
                            hoverEnabled: true
                            onClicked: {
                                page.activeTab = index
                                if (detailScroll.contentItem)
                                    detailScroll.contentItem.contentY = 0
                            }
                            background: Rectangle {
                                radius: 6
                                color: subTab.selected ? Colors.colors.surface0
                                       : (subTab.hovered ? Colors.colors.cardHover : "transparent")
                            }
                            contentItem: Text {
                                id: subTabLabel
                                text: subTab.modelData
                                color: subTab.selected ? Colors.colors.textPrimary : Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                font.weight: subTab.selected ? Font.DemiBold : Font.Medium
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                renderType: Text.NativeRendering
                            }
                        }
                    }
                    Item { Layout.fillWidth: true }
                }

                AppScrollView {
                    id: detailScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 0
                    clip: true
                    rightPadding: Colors.metrics.spacing16
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: detailScroll.availableWidth
                        spacing: Colors.metrics.spacing16

                        Card {
                            Layout.fillWidth: true
                            visible: page.activeTab === 0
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
                                onClicked: deleteDialog.open()
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        visible: page.activeTab === 1
                        title: "Overlay overrides"
                        subtitle: "Each control changes only this profile; the ↻ icon reverts it to the default."

                        Repeater {
                            model: [
                                { key: "overlay_anchor", label: "Anchor", options: ["above", "below", "top", "bottom", "manual", "inplace"] },
                                { key: "overlay_mode", label: "Mode", options: ["translation", "bilingual", "source"] },
                                { key: "overlay_font_weight", label: "Font weight", options: ["regular", "medium", "bold"] },
                                { key: "overlay_text_align", label: "Alignment", options: ["left", "center"] }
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

                    Card {
                        Layout.fillWidth: true
                        visible: page.activeTab === 2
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

                    Card {
                        Layout.fillWidth: true
                        visible: page.activeTab === 3
                        title: "Game & hooks"
                        subtitle: "Textractor / LunaHook for Proton and native Linux games. Use only with offline single-player games."

                        Connections {
                            target: App
                            function onActiveProfileChanged() {
                                gameExeField.text = App.gameExe
                                gameNotesField.syncText(App.gameNotes, true)
                                hookCodesField.syncText(App.hookCodesText, true)
                            }
                            function onStateChanged() {
                                if (!gameExeField.activeFocus && gameExeField.text !== App.gameExe)
                                    gameExeField.text = App.gameExe
                                gameNotesField.syncText(App.gameNotes, false)
                                hookCodesField.syncText(App.hookCodesText, false)
                            }
                        }

                        SettingRow {
                            resetKey: "input_mode"
                            resetTarget: "profile"
                            label: "Input mode"
                            description: "OCR reads the screen region; Text Hook reads dialogue directly from game memory"
                            AppComboBox {
                                id: profileInputModeCombo
                                Layout.preferredWidth: 200
                                Accessible.name: "Input mode"
                                model: ["ocr", "hook", "clipboard"]
                                displayFor: function(name) { return Labels.option(name) }
                                function syncIndex() {
                                    currentIndex = Math.max(0, model.indexOf(App.profileEditor.effectiveValues.input_mode || "ocr"))
                                }
                                Component.onCompleted: syncIndex()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileInputModeCombo.syncIndex() }
                                }
                                onActivated: App.profileEditor.setValue("input_mode", model[currentIndex])
                            }
                        }
                        SettingRow {
                            resetKey: "hook_backend"
                            resetTarget: "profile"
                            label: "Hook backend"
                            description: "Auto picks LunaHook/Textractor for Proton and CDP/Frida for native games"
                            AppComboBox {
                                id: profileHookBackendCombo
                                Layout.preferredWidth: 200
                                Accessible.name: "Hook backend"
                                model: ["auto", "lunahook", "textractor", "frida", "ldpreload", "cdp", "websocket", "procmem"]
                                displayFor: function(name) { return Labels.option(name) }
                                function syncIndex() {
                                    currentIndex = Math.max(0, model.indexOf(App.profileEditor.effectiveValues.hook_backend || "auto"))
                                }
                                Component.onCompleted: syncIndex()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileHookBackendCombo.syncIndex() }
                                }
                                onActivated: App.profileEditor.setValue("hook_backend", model[currentIndex])
                            }
                        }
                        NumericOverride {
                            label: "Text flush delay"
                            fieldKey: "hook_flush_ms"
                            minimum: 0
                            maximum: 2000
                            increment: 20
                            unit: "ms · coalesces character-by-character hooks"
                        }
                        SettingRow {
                            resetKey: "wine_prefix"
                            resetTarget: "profile"
                            label: "Proton prefix"
                            description: "Auto-detected from running Proton process"
                            ProfileSettingField {
                                Layout.preferredWidth: 220
                                fieldKey: "wine_prefix"
                                trimmed: true
                                placeholderText: "Auto-detect"
                            }
                        }
                        SettingRow {
                            label: "Game exe / PID"
                            AppTextField {
                                id: gameExeField
                                Layout.preferredWidth: 220
                                placeholderText: "game.exe, binary name, or PID"
                                Component.onCompleted: text = App.gameExe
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
                                id: processesButton
                                text: "Processes"
                                variant: "ghost"
                                onClicked: {
                                    App.refreshHookProcesses()
                                    processPickerPopup.open()
                                }
                            }
                            AppButton {
                                text: "Attach"
                                variant: "primary"
                                enabled: gameExeField.text.trim().length > 0
                                onClicked: App.hookAttach(gameExeField.text)
                            }
                            AppButton {
                                text: "Listen (LD_PRELOAD)"
                                variant: "ghost"
                                onClicked: App.hookListenPreload()
                            }
                            AppButton {
                                text: "Detach"
                                variant: "ghost"
                                enabled: App.hookAttached
                                onClicked: App.hookDetach()
                            }
                        }
                        Popup {
                            id: processPickerPopup
                            parent: processesButton
                            x: 0
                            y: processesButton.height + 6
                            width: 400
                            padding: 8
                            modal: false
                            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

                            background: Rectangle {
                                color: Colors.colors.mantle
                                radius: Colors.metrics.radiusMd
                                border.width: 1
                                border.color: Colors.colors.border
                            }

                            contentItem: ColumnLayout {
                                spacing: 6
                                Text {
                                    text: App.hookProcesses.length > 0
                                          ? ("Running processes (" + App.hookProcesses.length + ") — click to fill Game exe")
                                          : "No running processes found"
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    Layout.fillWidth: true
                                    wrapMode: Text.Wrap
                                }
                                ListView {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: Math.min(240, contentHeight)
                                    visible: App.hookProcesses.length > 0
                                    clip: true
                                    model: App.hookProcesses
                                    ScrollBar.vertical: AppScrollBar {}
                                    delegate: ItemDelegate {
                                        width: ListView.view ? ListView.view.width : 0
                                        height: 32
                                        topPadding: 0
                                        bottomPadding: 0
                                        leftPadding: 8
                                        rightPadding: 8
                                        hoverEnabled: true
                                        contentItem: RowLayout {
                                            spacing: 8
                                            Text {
                                                text: String(modelData.pid || "")
                                                color: Colors.colors.textMuted
                                                font.family: Colors.monoFamily
                                                font.pixelSize: Colors.metrics.fontMicro
                                                Layout.preferredWidth: 52
                                            }
                                            Text {
                                                text: String(modelData.name || modelData)
                                                color: Colors.colors.textPrimary
                                                font.family: Colors.fontFamily
                                                font.pixelSize: Colors.metrics.fontSmall
                                                elide: Text.ElideRight
                                                Layout.fillWidth: true
                                            }
                                            Badge {
                                                visible: !!(modelData.badge)
                                                text: String(modelData.badge || "")
                                                tone: (String(modelData.kind || "native") !== "native") ? "accent" : "muted"
                                            }
                                        }
                                        background: Rectangle {
                                            radius: 4
                                            color: parent.hovered ? Colors.colors.cardHover : "transparent"
                                        }
                                        onClicked: {
                                            var val = modelData.pid ? String(modelData.pid) : String(modelData.name || modelData)
                                            gameExeField.text = val
                                            processPickerPopup.close()
                                        }
                                    }
                                }
                            }
                        }
                        Text {
                            text: "Hook: " + (App.hookStatusText === "detached" ? "Detached" : App.hookStatusText)
                                  + (App.hookBackendActive ? " · " + App.hookBackendActive : "")
                                  + (App.hookThreadCount > 0 ? " · " + App.hookThreadCount + " threads" : "")
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }

                        // Live Textractor-style hook thread selector
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: App.hookAttached || App.hookThreadCount > 0
                            spacing: 6

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    text: "Hook threads (" + App.hookThreads.count + ")"
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    font.weight: Font.DemiBold
                                    Layout.fillWidth: true
                                }
                                AppTextField {
                                    Layout.preferredWidth: 160
                                    implicitHeight: 28
                                    placeholderText: "Filter threads…"
                                    onTextChanged: App.hookThreads.setFilterText(text)
                                }
                                AppButton {
                                    text: "Save selection"
                                    variant: "secondary"
                                    compact: true
                                    enabled: App.hookThreadCount > 0
                                    onClicked: App.saveSelectedHookThreads()
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: Math.min(220, Math.max(52, hookThreadsList.contentHeight + 8))
                                color: Colors.colors.inputBg
                                radius: Colors.metrics.radiusSm
                                border.width: 1
                                border.color: Colors.colors.border

                                Text {
                                    anchors.centerIn: parent
                                    visible: App.hookThreads.count === 0
                                    text: "Waiting for dialogue text from game…"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                                ListView {
                                    id: hookThreadsList
                                    anchors.fill: parent
                                    anchors.margins: 4
                                    clip: true
                                    model: App.hookThreads
                                    ScrollBar.vertical: AppScrollBar {}
                                    delegate: ItemDelegate {
                                        width: ListView.view ? ListView.view.width : 0
                                        height: 44
                                        leftPadding: 8
                                        rightPadding: 8
                                        hoverEnabled: true
                                        onClicked: App.selectHookThread(model.threadId, false)
                                        background: Rectangle {
                                            radius: 4
                                            color: model.selected ? Colors.colors.accentFaint
                                                 : (parent.hovered ? Colors.colors.cardHover : "transparent")
                                            border.width: model.selected ? 1 : 0
                                            border.color: Colors.colors.accent
                                        }
                                        contentItem: ColumnLayout {
                                            spacing: 2
                                            RowLayout {
                                                Layout.fillWidth: true
                                                spacing: 6
                                                AbstractButton {
                                                    implicitWidth: 18
                                                    implicitHeight: 18
                                                    onClicked: App.selectHookThread(model.threadId, true)
                                                    ToolTip.visible: hovered
                                                    ToolTip.text: "Toggle multi-thread selection"
                                                    contentItem: Text {
                                                        text: model.selected ? "●" : "○"
                                                        color: model.selected ? Colors.colors.accent : Colors.colors.textMuted
                                                        font.family: Colors.monoFamily
                                                        font.pixelSize: Colors.metrics.fontMicro
                                                        horizontalAlignment: Text.AlignHCenter
                                                        verticalAlignment: Text.AlignVCenter
                                                    }
                                                }
                                                Text {
                                                    text: model.name
                                                    color: model.selected ? Colors.colors.accent : Colors.colors.textPrimary
                                                    font.family: Colors.monoFamily
                                                    font.pixelSize: Colors.metrics.fontMicro
                                                    font.weight: model.selected ? Font.Bold : Font.Medium
                                                    elide: Text.ElideRight
                                                    Layout.fillWidth: true
                                                }
                                                Text {
                                                    text: model.hookCode || model.address
                                                    color: Colors.colors.textMuted
                                                    font.family: Colors.monoFamily
                                                    font.pixelSize: Colors.metrics.fontMicro
                                                    elide: Text.ElideMiddle
                                                    Layout.maximumWidth: 160
                                                }
                                                Text {
                                                    text: "×" + model.count
                                                    color: Colors.colors.textMuted
                                                    font.family: Colors.monoFamily
                                                    font.pixelSize: Colors.metrics.fontMicro
                                                }
                                            }
                                            Text {
                                                text: model.preview || "(no text yet)"
                                                color: Colors.colors.textSecondary
                                                font.family: Colors.fontFamily
                                                font.pixelSize: Colors.metrics.fontCaption
                                                elide: Text.ElideRight
                                                Layout.fillWidth: true
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // Live H/R/E code insertion + memory text search
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            AppTextField {
                                id: quickHookCodeField
                                Layout.fillWidth: true
                                placeholderText: "Add H/R/E code live (e.g. HS4@401000 or HV@libpango-1.0.so!pango_layout_set_text)"
                                font.family: Colors.monoFamily
                                onAccepted: {
                                    if (text.trim().length > 0) {
                                        App.addHookCode(text)
                                        text = ""
                                    }
                                }
                            }
                            AppButton {
                                text: "Add code"
                                variant: "secondary"
                                enabled: quickHookCodeField.text.trim().length > 0
                                onClicked: {
                                    App.addHookCode(quickHookCodeField.text)
                                    quickHookCodeField.text = ""
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: App.hookAttached
                            spacing: 8
                            AppTextField {
                                id: hookSearchField
                                Layout.fillWidth: true
                                placeholderText: "Search text visible on screen to find hooks…"
                                onAccepted: App.searchHookText(text)
                            }
                            AppButton {
                                text: "Find hooks"
                                variant: "ghost"
                                enabled: hookSearchField.text.trim().length > 0
                                onClicked: App.searchHookText(hookSearchField.text)
                            }
                        }
                        Repeater {
                            model: App.hookSearchResults
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    text: String(modelData.hook_code || modelData.addr || "")
                                    color: Colors.colors.accent
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                }
                                Text {
                                    text: String(modelData.preview || "")
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                                AppButton {
                                    text: "Use"
                                    variant: "ghost"
                                    compact: true
                                    onClicked: App.addHookCode(String(modelData.hook_code || ""))
                                }
                            }
                        }

                        Text {
                            text: "Saved hook codes · one H/R/E code per line"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        AppTextArea {
                            id: hookCodesField
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(64, contentHeight + topPadding + bottomPadding)
                            placeholderText: "HS4@401000"
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            Component.onCompleted: syncText(App.hookCodesText, true)
                        }
                        Text {
                            text: "Notes"
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBody
                        }
                        AppTextArea {
                            id: gameNotesField
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(64, contentHeight + topPadding + bottomPadding)
                            placeholderText: "Memo for this profile"
                            Component.onCompleted: syncText(App.gameNotes, true)
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 1
                            color: Colors.colors.divider
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                text: "Hook engine setup"
                                color: Colors.colors.textPrimary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontBody
                                font.weight: Font.DemiBold
                                Layout.fillWidth: true
                            }
                            AppButton {
                                objectName: "hookSetupRefreshButton"
                                text: "Revalidate"
                                variant: "ghost"
                                compact: true
                                onClicked: App.refreshHookSetup()
                            }
                            AppButton {
                                objectName: "hookSetupInstallBridgeButton"
                                text: "Install bundled bridge"
                                variant: "secondary"
                                compact: true
                                visible: !!(App.hookSetupReport.bundled_bridge
                                           && (App.hookSetupReport.bundled_bridge.bridge32
                                               || App.hookSetupReport.bundled_bridge.bridge64))
                                onClicked: App.installBundledHookBridge()
                            }
                        }
                        Text {
                            text: App.hookSetupReport.summary || "Checking hook engines…"
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Banner {
                            objectName: "hookSetupFlatpakBanner"
                            visible: !!App.hookSetupReport.flatpak
                            tone: "warning"
                            text: App.hookSetupReport.flatpak
                                  ? ((App.hookSetupReport.flatpak_guidance
                                      && App.hookSetupReport.flatpak_guidance.summary)
                                     ? App.hookSetupReport.flatpak_guidance.summary
                                     : "Flatpak sandbox limitation")
                                  : ""
                        }
                        Text {
                            objectName: "hookSetupFlatpakGuidance"
                            visible: !!App.hookSetupReport.flatpak
                            text: App.hookSetupReport.flatpak_guidance_text || ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupLunaMissing"
                            visible: !!(App.hookSetupReport.lunahook
                                        && App.hookSetupReport.lunahook.missing
                                        && App.hookSetupReport.lunahook.missing.length > 0)
                            text: App.hookSetupReport.lunahook
                                  ? ("LunaHook missing:\n" + (App.hookSetupReport.lunahook.missing_text || ""))
                                  : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupLunaIssues"
                            visible: !!(App.hookSetupReport.lunahook
                                        && App.hookSetupReport.lunahook.issues_text
                                        && App.hookSetupReport.lunahook.issues_text.length > 0)
                            text: App.hookSetupReport.lunahook
                                  ? (App.hookSetupReport.lunahook.issues_text || "")
                                  : ""
                            color: Colors.colors.warning
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupLunaGuidance"
                            visible: !!(App.hookSetupReport.lunahook
                                        && !App.hookSetupReport.lunahook.ok
                                        && App.hookSetupReport.lunahook.guidance_text
                                        && App.hookSetupReport.lunahook.guidance_text.length > 0)
                            text: App.hookSetupReport.lunahook
                                  ? (App.hookSetupReport.lunahook.guidance_text || "")
                                  : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupTextractorMissing"
                            visible: !!(App.hookSetupReport.textractor
                                        && App.hookSetupReport.textractor.missing
                                        && App.hookSetupReport.textractor.missing.length > 0)
                            text: App.hookSetupReport.textractor
                                  ? ("TextractorCLI missing:\n" + (App.hookSetupReport.textractor.missing_text || ""))
                                  : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupTextractorIssues"
                            visible: !!(App.hookSetupReport.textractor
                                        && App.hookSetupReport.textractor.issues_text
                                        && App.hookSetupReport.textractor.issues_text.length > 0)
                            text: App.hookSetupReport.textractor
                                  ? (App.hookSetupReport.textractor.issues_text || "")
                                  : ""
                            color: Colors.colors.warning
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupTextractorGuidance"
                            visible: !!(App.hookSetupReport.textractor
                                        && !App.hookSetupReport.textractor.ok
                                        && App.hookSetupReport.textractor.guidance_text
                                        && App.hookSetupReport.textractor.guidance_text.length > 0)
                            text: App.hookSetupReport.textractor
                                  ? (App.hookSetupReport.textractor.guidance_text || "")
                                  : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    text: "Auto-switch profile for running games"
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    wrapMode: Text.Wrap
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: "Watch processes and switch to a profile whose Game exe matches (skips while this profile has unsaved edits)."
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    wrapMode: Text.Wrap
                                    Layout.fillWidth: true
                                }
                            }
                            AppSwitch {
                                id: profileAutoSwitchToggle
                                objectName: "profileAutoSwitchToggle"
                                Accessible.name: "Auto-switch profile for running games"
                                function sync() {
                                    if (checked !== App.profileAutoSwitch)
                                        checked = App.profileAutoSwitch
                                }
                                Component.onCompleted: sync()
                                onToggled: {
                                    if (checked !== App.profileAutoSwitch)
                                        App.setProfileAutoSwitch(checked)
                                }
                                Connections {
                                    target: App
                                    function onStateChanged() {
                                        profileAutoSwitchToggle.sync()
                                    }
                                }
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        visible: page.activeTab === 0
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

                // Sticky bottom unsaved changes bar
                Rectangle {
                    Layout.fillWidth: true
                    Layout.rightMargin: Colors.metrics.spacing16
                    visible: App.profileEditor.dirty
                    implicitHeight: 46
                    radius: Colors.metrics.radiusMd
                    color: Colors.colors.mantle
                    border.width: 1
                    border.color: Colors.colors.border

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 14
                        anchors.rightMargin: 10
                        spacing: 10

                        StatusDot { state: "warn" }
                        Text {
                            Layout.fillWidth: true
                            text: "Unsaved changes to " + App.activeProfile
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }
                        AppButton {
                            text: "Discard"
                            variant: "ghost"
                            compact: true
                            onClicked: App.discardProfile()
                        }
                        AppButton {
                            text: "Save profile"
                            iconName: "check"
                            variant: "primary"
                            compact: true
                            onClicked: App.saveProfile()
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
        readonly property string trimmedName: newName.text.trim()
        readonly property bool isDuplicate: (App.profiles.names || []).indexOf(trimmedName) >= 0
        readonly property bool canCreate: trimmedName.length > 0 && !isDuplicate
        onOpened: {
            newName.clear()
            newName.forceActiveFocus()
            standardButton(Dialog.Ok).enabled = false
        }
        contentItem: ColumnLayout {
            spacing: 6
            AppTextField {
                id: newName
                Layout.fillWidth: true
                placeholderText: "Profile name"
                onTextChanged: {
                    if (newDialog.visible)
                        newDialog.standardButton(Dialog.Ok).enabled = newDialog.canCreate
                }
                onAccepted: {
                    if (newDialog.canCreate)
                        newDialog.accept()
                }
            }
            Text {
                visible: newDialog.isDuplicate
                text: "A profile named '" + newDialog.trimmedName + "' already exists."
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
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
            width: deleteDialog.availableWidth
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
