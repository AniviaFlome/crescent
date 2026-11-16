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
            title: "Appearance"
            subtitle: "Catppuccin flavors and accent colors"

            SettingRow {
                label: "Theme"
                description: "Mocha is the default. System follows the desktop."
                AppComboBox {
                    Layout.preferredWidth: 180
                    model: Colors.availableFlavors
                    currentIndex: Math.max(0, model.indexOf(App.settings.values.theme))
                    onActivated: App.setTheme(model[currentIndex])
                }
            }

            SettingRow {
                label: "Accent"
                description: "Selection, focus rings and the live indicator"
                Flow {
                    Layout.preferredWidth: 280
                    spacing: 8

                    Repeater {
                        model: Colors.availableAccents
                        ColorSwatch {
                            swatchColor: Colors.colors[modelData]
                            selected: App.settings.values.accent === modelData
                            onClicked: App.setAccent(modelData)
                        }
                    }
                }
            }
        }

        Card {
            Layout.fillWidth: true
            title: "Behavior"

            SettingRow {
                label: "Start minimized"
                description: "Open in the background"
                AppSwitch {
                    checked: App.settings.values.start_minimized
                    onToggled: App.settings.setValue("start_minimized", checked)
                }
            }

            SettingRow {
                label: "History limit"
                description: "Lines kept in memory and in history.jsonl"
                AppSpinBox {
                    from: 20; to: 2000; stepSize: 20
                    value: App.settings.values.history_limit
                    onValueModified: App.settings.setValue("history_limit", value)
                }
            }

            SettingRow {
                label: "Config folder"
                description: "~/.config/crescent"
                AppButton {
                    text: "Open"
                    iconName: "folder-open"
                    onClicked: App.openConfigFolder()
                }
            }
        }

        Item { Layout.preferredHeight: 1 }
    }
}
