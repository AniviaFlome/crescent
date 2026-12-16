import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "Labels.js" as Labels

Card {
    Layout.fillWidth: true
    title: qsTranslate("GeneralSettings", "Behavior")

    SettingRow {
        resetKey: "start_minimized"
        label: qsTranslate("GeneralSettings", "Start minimized")
        description: qsTranslate("GeneralSettings", "Open in the background")
        SettingSwitch {
            configKey: "start_minimized"
            Accessible.name: qsTranslate("GeneralSettings", "Start minimized")
        }
    }

    SettingRow {
        resetKey: "close_to_tray"
        label: qsTranslate("GeneralSettings", "Close to tray")
        description: qsTranslate("GeneralSettings", "Closing the window keeps Crescent running in the tray")
        SettingSwitch {
            configKey: "close_to_tray"
            Accessible.name: qsTranslate("GeneralSettings", "Close to tray")
        }
    }

    SettingRow {
        label: qsTranslate("GeneralSettings", "Minimize now")
        description: qsTranslate("GeneralSettings", "Send the window to the background without restarting")
        AppButton {
            text: qsTranslate("GeneralSettings", "Minimize")
            iconName: "chevron-down"
            variant: "secondary"
            onClicked: App.minimizeWindow()
        }
    }

    SettingRow {
        resetKey: "clipboard_auto_output"
        label: qsTranslate("GeneralSettings", "Auto-output to clipboard")
        description: qsTranslate("GeneralSettings", "Copy results automatically as you translate")
        SettingComboBox {
            Layout.preferredWidth: 160
            configKey: "clipboard_auto_output"
            model: ["off", "translation", "original", "both"]
            displayFor: function(name) { return Labels.option(name) }
            Accessible.name: qsTranslate("GeneralSettings", "Auto-output to clipboard")
        }
    }

    SettingRow {
        resetKey: "history_autosave"
        label: qsTranslate("GeneralSettings", "History autosave")
        description: qsTranslate("GeneralSettings", "Append every line to history/YYYY-MM-DD.txt")
        SettingSwitch {
            configKey: "history_autosave"
            Accessible.name: qsTranslate("GeneralSettings", "History autosave")
        }
    }
    SettingRow {
        resetKey: "network_enabled"
        label: qsTranslate("GeneralSettings", "Local API")
        description: qsTranslate("GeneralSettings", "127.0.0.1:45727 /api/translate + /api/dictionary") + (App.networkRunning ? qsTranslate("GeneralSettings", " · running") : "")
        SettingSwitch {
            configKey: "network_enabled"
            Accessible.name: qsTranslate("GeneralSettings", "Local API")
        }
    }

    SettingRow {
        resetKey: "history_limit"
        label: qsTranslate("GeneralSettings", "History limit")
        description: qsTranslate("GeneralSettings", "Lines kept in memory and in history.jsonl")
        SettingSpinBox {
            configKey: "history_limit"
            from: 20; to: 10000; stepSize: 20
            Accessible.name: qsTranslate("GeneralSettings", "History limit")
        }
    }

    SettingRow {
        label: qsTranslate("GeneralSettings", "Config folder")
        description: qsTranslate("GeneralSettings", "Stores config.json, profiles, and history.jsonl")
        AppButton {
            text: qsTranslate("GeneralSettings", "Open")
            iconName: "folder-open"
            onClicked: App.openConfigFolder()
        }
    }
}
