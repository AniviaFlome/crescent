import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../settings"

Item {
    id: page
    Accessible.name: qsTr("Settings")

    readonly property var categories: [
        { icon: "sliders-horizontal", label: qsTr("General"), keywords: "theme accent font live behavior tray clipboard history api dictionary jmdict edict yomitan jisho tokenizer furigana offline lookup tts speech duck ducking anki ankiconnect note type model deck fields tags duplicate context sentence config" },
        { icon: "monitor", label: qsTr("Capture"), keywords: "backend portal grim mss interval poll trigger settle stability change threshold boxes window monitor" },
        { icon: "scan", label: qsTr("OCR"), keywords: "engine rapid manga tesseract ocrspace gvision cuda gpu model onnx color filter vertical cleanup replace rules" },
        { icon: "languages", label: qsTr("Translation"), keywords: "provider chain google deepl bing mymemory lingva libre ollama llm openai cache throttle context glossary prompt" },
        { icon: "captions", label: qsTr("Overlay"), keywords: "subtitle mode anchor inplace in-game inpaint hud offset width lines monitor fade font weight align line height opacity color plate radius padding edges click through blur preview" },
        { icon: "keyboard", label: qsTr("Hotkeys"), keywords: "shortcut global portal trigger niri hyprland sway kde gnome keybind capture pause overlay region palette minimize" },
        { icon: "terminal", label: qsTr("Advanced"), keywords: "config json onboarding experimental hook frida" },
        { icon: "info", label: qsTr("About"), keywords: "version license credits diagnostics troubleshooting" }
    ]

    property var searchResults: []

    function matchesFilter(idx) {
        var q = settingsFilter.text.trim().toLowerCase()
        if (!q)
            return true
        var cat = page.categories[idx]
        return cat.label.toLowerCase().indexOf(q) >= 0
               || cat.keywords.indexOf(q) >= 0
    }

    function _walkRows(node, pageIdx, catLabel, cardTitle, q, out) {
        if (!node)
            return
        var nextCard = cardTitle
        if (typeof node.title === "string" && node.title !== "" && typeof node.subtitle === "string")
            nextCard = node.title
        if (typeof node.label === "string" && node.label !== "" && typeof node.resetKey === "string") {
            var hay = (node.label + " " + (node.description || "") + " " + (node.keywords || "")
                       + " " + (node.resetKey || "") + " " + nextCard + " " + catLabel).toLowerCase()
            if (hay.indexOf(q) >= 0) {
                out.push({
                    pageIndex: pageIdx,
                    category: catLabel,
                    card: nextCard,
                    label: node.label,
                    description: node.description || "",
                    row: node
                })
            }
            return
        }
        var kids = node.contentItem ? [node.contentItem] : []
        if (node.children && node.children.length) {
            for (var i = 0; i < node.children.length; i++)
                kids.push(node.children[i])
        }
        for (var j = 0; j < kids.length; j++)
            _walkRows(kids[j], pageIdx, catLabel, nextCard, q, out)
    }

    function rebuildSearchResults(raw) {
        var q = (raw || "").trim().toLowerCase()
        if (!q) {
            page.searchResults = []
            return
        }
        var out = []
        for (var i = 0; i < settingsStack.count; i++) {
            var catLabel = i < page.categories.length ? page.categories[i].label : ""
            _walkRows(settingsStack.children[i], i, catLabel, "", q, out)
        }
        page.searchResults = out
    }

    function jumpToResult(hit) {
        if (!hit)
            return
        settingsFilter.text = ""
        App.setSettingsPage(hit.pageIndex)
        Qt.callLater(function() {
            var pg = settingsStack.children[hit.pageIndex]
            var flick = pg && pg.scrollFlickable ? pg.scrollFlickable : (pg && pg.contentItem ? pg.contentItem : null)
            if (!flick || !hit.row)
                return
            var pt = hit.row.mapToItem(flick.contentItem, 0, 0)
            var maxY = Math.max(0, flick.contentHeight - flick.height)
            flick.contentY = Math.max(0, Math.min(maxY, pt.y - 24))
        })
    }

    Shortcut {
        sequences: [StandardKey.Find]
        enabled: App.currentPage === 3 && !App.hotkeyCaptureActive
        onActivated: {
            settingsFilter.forceActiveFocus()
            settingsFilter.selectAll()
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
            title: qsTr("Settings")
            subtitle: qsTr("Configure capture, translation and subtitles.")

            AppButton {
                objectName: "settingsHeaderResetButton"
                text: qsTr("Reset defaults")
                iconName: "refresh-cw"
                variant: "ghost"
                onClicked: resetDialog.open()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.preferredWidth: 176
                Layout.fillHeight: true
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 0

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 8

                    AppTextField {
                        id: settingsFilter
                        Layout.fillWidth: true
                        implicitHeight: 30
                        leftPadding: 8
                        rightPadding: settingsFilter.text.length > 0 ? 28 : 8
                        font.pixelSize: Colors.metrics.fontCaption
                        placeholderText: qsTr("Search settings…")
                        Accessible.name: qsTr("Filter settings categories")
                        Accessible.description: qsTr("Search all settings by keyword; Escape clears")
                        Keys.onEscapePressed: function(event) {
                            if (text !== "") {
                                text = ""
                                event.accepted = true
                            }
                        }
                        onTextChanged: {
                            page.rebuildSearchResults(text)
                        }
                        IconButton {
                            visible: settingsFilter.text.length > 0
                            iconName: "x"
                            iconSize: 12
                            implicitWidth: 22
                            implicitHeight: 22
                            tooltip: qsTr("Clear search")
                            anchors.right: parent.right
                            anchors.rightMargin: 3
                            anchors.verticalCenter: parent.verticalCenter
                            onClicked: {
                                settingsFilter.text = ""
                                settingsFilter.forceActiveFocus()
                            }
                        }
                    }

                    ScrollView {
                        id: navigation
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        contentWidth: availableWidth
                        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                        ScrollBar.vertical: AppScrollBar {}

                        ColumnLayout {
                            width: navigation.availableWidth
                            spacing: 2
                            Repeater {
                                id: navRepeater
                                model: page.categories
                                NavItem {
                                    Layout.fillWidth: true
                                    iconName: modelData.icon
                                    label: modelData.label
                                    active: index === App.settingsPage
                                    opacity: page.matchesFilter(index) ? 1.0 : 0.38
                                    onClicked: App.setSettingsPage(index)
                                    Keys.onUpPressed: function(event) {
                                        var prev = (index + navRepeater.count - 1) % navRepeater.count
                                        App.setSettingsPage(prev)
                                        navRepeater.itemAt(prev).forceActiveFocus(Qt.TabFocusReason)
                                        event.accepted = true
                                    }
                                    Keys.onDownPressed: function(event) {
                                        var next = (index + 1) % navRepeater.count
                                        App.setSettingsPage(next)
                                        navRepeater.itemAt(next).forceActiveFocus(Qt.TabFocusReason)
                                        event.accepted = true
                                    }
                                    Keys.onPressed: function(event) {
                                        if (event.key === Qt.Key_Home) {
                                            App.setSettingsPage(0)
                                            navRepeater.itemAt(0).forceActiveFocus(Qt.TabFocusReason)
                                            event.accepted = true
                                        } else if (event.key === Qt.Key_End) {
                                            var last = navRepeater.count - 1
                                            App.setSettingsPage(last)
                                            navRepeater.itemAt(last).forceActiveFocus(Qt.TabFocusReason)
                                            event.accepted = true
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Colors.metrics.spacing12

                StackLayout {
                    id: settingsStack
                    visible: settingsFilter.text.trim() === ""
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: App.settingsPage

                    GeneralSettings {}
                    CaptureSettings {}
                    OcrSettings {}
                    TranslationSettings {}
                    OverlaySettings {}
                    HotkeySettings {}
                    AdvancedSettings {}
                    AboutSettings {}
                }

                AppScrollView {
                    id: searchResultsView
                    visible: settingsFilter.text.trim() !== ""
                    clip: true
                    rightPadding: Colors.metrics.spacing16
                    contentWidth: availableWidth
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                ColumnLayout {
                    width: searchResultsView.availableWidth
                    spacing: Colors.metrics.spacing12

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Text {
                            text: page.searchResults.length + (page.searchResults.length === 1 ? qsTr(" matching option") : qsTr(" matching options"))
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                        }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            text: qsTr("Clear search")
                            variant: "ghost"
                            onClicked: settingsFilter.text = ""
                        }
                    }

                    Text {
                        visible: page.searchResults.length === 0
                        Layout.fillWidth: true
                        text: qsTr("No matching options found. Try terms like \"in-place\", \"overlay\", \"duck\", \"hotkey\", or \"cuda\".")
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontBody
                        wrapMode: Text.Wrap
                    }

                    Repeater {
                        model: page.searchResults
                        Rectangle {
                            id: hitCard
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: hitCol.implicitHeight + 24
                            radius: Colors.metrics.radiusMd
                            color: hitMouse.containsMouse || hitCard.activeFocus
                                   ? Colors.colors.surface0 : Colors.colors.mantle
                            border.width: (hitMouse.containsMouse || hitCard.activeFocus) ? 2 : 1
                            border.color: (hitMouse.containsMouse || hitCard.activeFocus)
                                          ? Colors.colors.accent : Colors.colors.border
                            activeFocusOnTab: true
                            Accessible.role: Accessible.Button
                            Accessible.name: hitCard.modelData.label
                            Accessible.description: (hitCard.modelData.category || "")
                                                    + (hitCard.modelData.card ? " · " + hitCard.modelData.card : "")
                                                    + (hitCard.modelData.description ? ". " + hitCard.modelData.description : "")
                            Accessible.focusable: true
                            Accessible.onPressAction: page.jumpToResult(hitCard.modelData)
                            function activate() {
                                page.jumpToResult(hitCard.modelData)
                            }
                            Keys.onReturnPressed: function(event) {
                                hitCard.activate()
                                event.accepted = true
                            }
                            Keys.onEnterPressed: function(event) {
                                hitCard.activate()
                                event.accepted = true
                            }
                            Keys.onSpacePressed: function(event) {
                                hitCard.activate()
                                event.accepted = true
                            }

                            ColumnLayout {
                                id: hitCol
                                anchors.fill: parent
                                anchors.margins: 12
                                spacing: 4

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8
                                    Text {
                                        text: hitCard.modelData.label
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontBody
                                        font.weight: Font.Medium
                                        Layout.fillWidth: true
                                        wrapMode: Text.Wrap
                                    }
                                    Badge {
                                        text: hitCard.modelData.category + (hitCard.modelData.card ? " · " + hitCard.modelData.card : "")
                                        tone: "neutral"
                                    }
                                }

                                Text {
                                    visible: hitCard.modelData.description !== ""
                                    text: hitCard.modelData.description
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    Layout.fillWidth: true
                                    wrapMode: Text.Wrap
                                }
                            }

                            MouseArea {
                                id: hitMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    hitCard.forceActiveFocus(Qt.MouseFocusReason)
                                    page.jumpToResult(hitCard.modelData)
                                }
                            }
                        }
                    }
                }
            }

                // Sticky bottom unsaved changes bar (persists across every
                // settings category and while scrolling).
                Rectangle {
                    objectName: "settingsUnsavedBar"
                    Layout.fillWidth: true
                    Layout.rightMargin: Colors.metrics.spacing16
                    visible: App.settings.dirty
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

                        Badge {
                            objectName: "settingsUnsavedBadge"
                            text: qsTr("Unsaved")
                            tone: "warning"
                        }
                        Text {
                            objectName: "settingsUnsavedLabel"
                            Layout.fillWidth: true
                            text: qsTr("Unsaved settings changes — Discard to revert, Save settings to apply")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            elide: Text.ElideRight
                        }
                        AppButton {
                            objectName: "settingsResetButton"
                            text: qsTr("Reset defaults")
                            variant: "ghost"
                            compact: true
                            onClicked: resetDialog.open()
                        }
                        AppButton {
                            objectName: "settingsDiscardButton"
                            text: qsTr("Discard")
                            variant: "ghost"
                            compact: true
                            onClicked: App.discardSettings()
                        }
                        AppButton {
                            objectName: "settingsSaveButton"
                            text: qsTr("Save settings")
                            iconName: "check"
                            variant: "primary"
                            compact: true
                            onClicked: App.saveSettings()
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: resetDialog
        title: qsTr("Reset all settings?")
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(420, page.width - 32)
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: resetCancelButton.forceActiveFocus(Qt.OtherFocusReason)
        contentItem: ColumnLayout {
            spacing: 16
            Text {
                Layout.fillWidth: true
                Accessible.role: Accessible.StaticText
                Accessible.name: text
                text: qsTr("Reset every setting and the provider chain to their defaults? This updates the draft only — Discard restores your saved settings, or Save afterwards to apply. Your profiles and profile order are kept.")
                color: Colors.colors.textPrimary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontBody
                wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Item { Layout.fillWidth: true }
                AppButton {
                    id: resetCancelButton
                    text: qsTr("Cancel")
                    variant: "ghost"
                    onClicked: resetDialog.reject()
                }
                AppButton {
                    text: qsTr("Reset defaults")
                    variant: "danger"
                    onClicked: resetDialog.accept()
                }
            }
        }
        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.border
            Accessible.role: Accessible.Dialog
            Accessible.name: qsTr("Reset all settings?")
            Accessible.description: qsTr("Confirms resetting all settings to defaults; Escape cancels")
        }
        onAccepted: App.resetSettingsToDefaults()
    }
}
