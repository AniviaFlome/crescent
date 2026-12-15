import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

AppScrollView {
    id: root
    property string compositor: "Niri"
    clip: true
    rightPadding: Colors.metrics.spacing16
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: AppScrollBar {}

    function snippetFor(name) {
        if (name === "Hyprland")
            return "bind = SUPER SHIFT, T, exec, crescent --trigger\n"
                 + "bind = SUPER SHIFT, O, exec, crescent --toggle-overlay\n"
                 + "bind = SUPER SHIFT, P, exec, crescent --toggle-pause"
        if (name === "Sway")
            return "bindsym $mod+Shift+t exec crescent --trigger\n"
                 + "bindsym $mod+Shift+o exec crescent --toggle-overlay\n"
                 + "bindsym $mod+Shift+p exec crescent --toggle-pause"
        if (name === "KDE")
            return "System Settings → Shortcuts → Custom Shortcuts\n"
                 + "Command: crescent --trigger\nTrigger: Meta+Shift+T"
        if (name === "GNOME")
            return "Settings → Keyboard → Custom Shortcuts\n"
                 + "Command: crescent --trigger\nShortcut: Super+Shift+T"
        return "binds {\n"
             + "    Mod+Shift+T { spawn \"crescent\" \"--trigger\"; }\n"
             + "    Mod+Shift+O { spawn \"crescent\" \"--toggle-overlay\"; }\n"
             + "    Mod+Shift+P { spawn \"crescent\" \"--toggle-pause\"; }\n"
             + "}"
    }

    readonly property var inAppBindings: [
        { key: "hotkey_region", label: qsTr("Pick region"), hint: qsTr("Select the capture area") },
        { key: "hotkey_capture", label: qsTr("Capture / trigger"), hint: qsTr("OCR the selected region (also bound globally when portal shortcut is enabled)") },
        { key: "hotkey_pause", label: qsTr("Pause / resume"), hint: qsTr("Start or stop automatic translation") },
        { key: "hotkey_overlay", label: qsTr("Show / hide overlay"), hint: qsTr("Toggle the subtitle plate") },
        { key: "hotkey_palette", label: qsTr("Command palette"), hint: qsTr("Search pages and actions") },
        { key: "hotkey_minimize", label: qsTr("Minimize window"), hint: qsTr("Send Crescent to the background") }
    ]

    readonly property string duplicateText: {
        var seen = {}
        var dup = []
        for (var i = 0; i < inAppBindings.length; i++) {
            var v = String(App.settings.values[inAppBindings[i].key] || "")
                    .trim().toUpperCase()
            if (v === "") continue
            if (seen[v]) {
                if (dup.indexOf(v) < 0) dup.push(v)
            } else {
                seen[v] = true
            }
        }
        return dup.length > 0 ? qsTr("Duplicate binding: ") + dup.join(", ")
                              : ""
    }

    ColumnLayout {
        width: root.availableWidth
        spacing: Colors.metrics.spacing16

        Card {
            Layout.fillWidth: true
            title: qsTr("Global shortcut")
            subtitle: qsTr("Wayland has no key grab; the portal asks once and remembers")

            SettingRow {
                resetKey: "global_hotkey"
                label: qsTr("Enable portal shortcut")
                description: qsTr("Binds the Capture / trigger shortcut (")
                             + (App.settings.values.hotkey_capture || qsTr("none"))
                             + qsTr(") system-wide · shows a compositor dialog the first time")
                SettingSwitch {
                    configKey: "global_hotkey"
                    Accessible.name: qsTr("Enable portal shortcut")
                }
            }

            RowLayout {
                Layout.fillWidth: true
                visible: App.globalHotkeyStatus !== ""
                spacing: 8
                Badge {
                    text: App.globalHotkeyStatus.indexOf("failed") >= 0
                          || App.globalHotkeyStatus.indexOf("unavailable") >= 0
                          ? qsTr("Portal error") : qsTr("Portal")
                    tone: App.globalHotkeyStatus.indexOf("failed") >= 0
                          || App.globalHotkeyStatus.indexOf("unavailable") >= 0
                          ? "warning" : "success"
                }
                Text {
                    Layout.fillWidth: true
                    text: App.globalHotkeyStatus
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    wrapMode: Text.Wrap
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Overlay quick controls")
            subtitle: qsTr("Adjust the live overlay font size and position without leaving the game view. Also available in Console → More actions and the command palette.")

            OverlayQuickControls {
                id: hotkeyOverlayQuickControls
                objectName: "hotkeyOverlayQuickControls"
                objectNamePrefix: "hotkeyOverlay"
                Layout.fillWidth: true
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("Compositor bind")
            subtitle: qsTr("Recommended: no dialog and no portal dependency")

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                AppComboBox {
                    Layout.preferredWidth: 160
                    model: ["Niri", "Hyprland", "Sway", "KDE", "GNOME"]
                    currentIndex: Math.max(0, model.indexOf(root.compositor))
                    onActivated: root.compositor = model[currentIndex]
                    Accessible.name: qsTr("Compositor preset")
                }
                AppButton {
                    text: qsTr("Copy snippet")
                    iconName: "copy"
                    variant: "secondary"
                    onClicked: App.copyText(root.snippetFor(root.compositor))
                }
                Item { Layout.fillWidth: true }
            }

            AppTextArea {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(110, contentHeight + topPadding + bottomPadding)
                Accessible.name: qsTr("Compositor shortcut snippet")
                Accessible.description: qsTr("Read-only shortcut configuration snippet for the selected compositor")
                textFormat: TextEdit.PlainText
                readOnly: true
                text: root.snippetFor(root.compositor)
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontCaption
            }
        }

        Card {
            Layout.fillWidth: true
            title: qsTr("In-app shortcuts")
            subtitle: qsTr("Rebind any action; Escape clears a binding. Changes apply after Save settings.")

            component ShortcutField: HotkeyField {
                id: field
                required property string fieldKey
                property string accessibleLabel: ""

                Layout.preferredWidth: 200
                label: accessibleLabel
                sequence: App.settings.values[fieldKey] || ""
                Connections {
                    target: App.settings
                    function onValuesChanged() {
                        var v = App.settings.values[field.fieldKey] || ""
                        if (field.sequence !== v)
                            field.sequence = v
                    }
                }
                onCaptured: function(sequence) {
                    if ((App.settings.values[field.fieldKey] || "") !== sequence)
                        App.settings.setValue(field.fieldKey, sequence)
                }
            }

            Repeater {
                model: root.inAppBindings

                SettingRow {
                    resetKey: modelData.key
                    label: modelData.label
                    description: modelData.hint
                    ShortcutField {
                        fieldKey: modelData.key
                        accessibleLabel: modelData.label
                    }
                }
            }

            Text {
                visible: root.duplicateText !== ""
                text: root.duplicateText
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
