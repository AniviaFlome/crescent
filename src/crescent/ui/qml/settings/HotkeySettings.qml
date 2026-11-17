import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

ScrollView {
    id: root
    property string compositor: "niri"
    clip: true
    rightPadding: Colors.metrics.spacing12
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: AppScrollBar {}

    function snippetFor(name) {
        if (name === "Hyprland")
            return "bind = SUPER SHIFT, T, exec, crescent --ocr-once"
        if (name === "sway")
            return "bindsym $mod+Shift+t exec crescent --ocr-once"
        if (name === "KDE")
            return "System Settings → Shortcuts → Custom Shortcuts\n"
                 + "Command: crescent --ocr-once\nTrigger: Meta+Shift+T"
        if (name === "GNOME")
            return "Settings → Keyboard → Custom Shortcuts\n"
                 + "Command: crescent --ocr-once\nShortcut: Super+Shift+T"
        return "binds {\n    Mod+Shift+T { spawn \"crescent\" \"--ocr-once\"; }\n}"
    }

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: "Global shortcut"
            subtitle: "Wayland has no key grab; the portal asks once and remembers"

            SettingRow {
                resetKey: "global_hotkey"
                label: "Enable portal shortcut"
                description: "Shows a compositor confirmation dialog the first time"
                AppSwitch {
                    checked: App.settings.values.global_hotkey
                    onToggled: App.settings.setValue("global_hotkey", checked)
                }
            }

            SettingRow {
                resetKey: "hotkey_trigger"
                label: "Trigger"
                description: "Click and press a combination. Escape clears it. Save to apply."
                HotkeyField {
                    id: triggerField
                    Layout.preferredWidth: 220
                    sequence: App.settings.values.hotkey_trigger
                    Connections {
                        target: App.settings
                        function onValuesChanged() {
                            triggerField.sequence = App.settings.values.hotkey_trigger
                        }
                    }
                    onCaptured: function(sequence) {
                        App.settings.setValue("hotkey_trigger", sequence)
                    }
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Compositor bind"
            subtitle: "Recommended: no dialog and no portal dependency"

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["niri", "Hyprland", "sway", "KDE", "GNOME"]
                    currentIndex: Math.max(0, model.indexOf(root.compositor))
                    onActivated: root.compositor = model[currentIndex]
                }
                AppButton {
                    text: "Copy snippet"
                    iconName: "copy"
                    variant: "secondary"
                    onClicked: App.copyText(root.snippetFor(root.compositor))
                }
                Item { Layout.fillWidth: true }
            }

            TextArea {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(110, contentHeight + topPadding + bottomPadding)
                selectByMouse: true
                textFormat: TextEdit.PlainText
                readOnly: true
                wrapMode: TextArea.Wrap
                text: root.snippetFor(root.compositor)
                color: Colors.colors.textPrimary
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontCaption

                background: Rectangle {
                    radius: Colors.metrics.radiusSm
                    color: Colors.colors.inputBg
                    border.width: 1
                    border.color: Colors.colors.inputBorder
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "In-app shortcuts"

            Text {
                text: "F7 pick region · F8 OCR once · F9 pause/resume · Ctrl+K command palette"
                color: Colors.colors.textSecondary
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontSmall
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
