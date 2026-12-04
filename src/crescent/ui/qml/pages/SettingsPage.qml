import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"
import "../settings"

Item {
    id: page

    readonly property var categories: [
        { icon: "sliders-horizontal", label: "General", keywords: "theme accent font live behavior tray clipboard history api tts speech duck ducking anki config" },
        { icon: "monitor", label: "Capture", keywords: "backend portal grim mss interval poll trigger settle stability change threshold boxes window monitor" },
        { icon: "scan", label: "OCR", keywords: "engine rapid manga tesseract ocrspace gvision cuda gpu model onnx color filter vertical cleanup replace rules" },
        { icon: "languages", label: "Translation", keywords: "provider chain google deepl bing mymemory lingva libre ollama llm openai cache throttle context glossary prompt" },
        { icon: "captions", label: "Overlay", keywords: "subtitle mode anchor inplace in-game inpaint hud offset width lines monitor fade font weight align line height opacity color plate radius padding edges click through blur preview" },
        { icon: "keyboard", label: "Hotkeys", keywords: "shortcut global portal trigger niri hyprland sway kde gnome keybind capture pause overlay region palette minimize" },
        { icon: "terminal", label: "Advanced", keywords: "config json onboarding experimental hook frida" },
        { icon: "info", label: "About", keywords: "version license credits diagnostics troubleshooting" }
    ]

    function matchesFilter(idx) {
        var q = settingsFilter.text.trim().toLowerCase()
        if (!q)
            return true
        var cat = page.categories[idx]
        return cat.label.toLowerCase().indexOf(q) >= 0
               || cat.keywords.indexOf(q) >= 0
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
            title: "Settings"
            subtitle: App.settings.dirty ? "Unsaved changes · Save to persist and apply settings." : "Configure capture, translation and subtitles."

            Badge {
                visible: App.settings.dirty
                text: "Unsaved"
                tone: "warning"
            }
            AppButton {
                text: "Revert"
                variant: "ghost"
                enabled: App.settings.dirty
                onClicked: App.revertSettings()
            }
            AppButton {
                text: "Reset defaults"
                iconName: "refresh-cw"
                variant: "ghost"
                onClicked: resetDialog.open()
            }
            AppButton {
                text: "Save settings"
                iconName: "check"
                variant: "primary"
                enabled: App.settings.dirty
                onClicked: App.saveSettings()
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
                border.width: 1
                border.color: Colors.colors.border

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 8
                    spacing: 8

                    AppTextField {
                        id: settingsFilter
                        Layout.fillWidth: true
                        implicitHeight: 30
                        leftPadding: 8
                        rightPadding: 8
                        font.pixelSize: Colors.metrics.fontCaption
                        placeholderText: "Jump to setting…"
                        Accessible.name: "Filter settings categories"
                        onTextChanged: {
                            var q = text.trim().toLowerCase()
                            if (!q)
                                return
                            if (!page.matchesFilter(App.settingsPage)) {
                                for (var i = 0; i < page.categories.length; i++) {
                                    if (page.matchesFilter(i)) {
                                        App.setSettingsPage(i)
                                        break
                                    }
                                }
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
                                    Keys.onUpPressed: {
                                        var prev = (index + navRepeater.count - 1) % navRepeater.count
                                        App.setSettingsPage(prev)
                                        navRepeater.itemAt(prev).forceActiveFocus(Qt.TabFocusReason)
                                    }
                                    Keys.onDownPressed: {
                                        var next = (index + 1) % navRepeater.count
                                        App.setSettingsPage(next)
                                        navRepeater.itemAt(next).forceActiveFocus(Qt.TabFocusReason)
                                    }
                                }
                            }
                        }
                    }
                }
            }

            StackLayout {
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
        }
    }

    Dialog {
        id: resetDialog
        title: "Reset all settings?"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(420, page.width - 32)
        padding: 16
        contentItem: ColumnLayout {
            spacing: 16
            Text {
                Layout.fillWidth: true
                text: "Reset every setting and the provider chain to their defaults? Save afterwards to apply. Your profiles and profile order are kept."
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
                    text: "Cancel"
                    variant: "ghost"
                    onClicked: resetDialog.reject()
                }
                AppButton {
                    text: "Reset defaults"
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
        }
        onAccepted: App.resetSettingsToDefaults()
    }
}
