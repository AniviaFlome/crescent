import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Card {
    Layout.fillWidth: true
    title: qsTranslate("GeneralSettings", "Live view")
    subtitle: qsTranslate("GeneralSettings", "The translation workspace card")

    SettingRow {
        resetKey: "live_translation_pt"
        label: qsTranslate("GeneralSettings", "Translation size")
        description: qsTranslate("GeneralSettings", "Big translated line, in points")
        SettingSpinBox {
            configKey: "live_translation_pt"
            from: 10; to: 40
            suffix: " pt"
            Accessible.name: qsTranslate("GeneralSettings", "Translation size")
        }
    }

    SettingRow {
        resetKey: "live_src_pt"
        label: qsTranslate("GeneralSettings", "Source size")
        description: qsTranslate("GeneralSettings", "Original line above it, in points")
        SettingSpinBox {
            configKey: "live_src_pt"
            from: 9; to: 32
            suffix: " pt"
            Accessible.name: qsTranslate("GeneralSettings", "Source size")
        }
    }

    SettingRow {
        resetKey: "live_show_source"
        label: qsTranslate("GeneralSettings", "Show source text")
        description: qsTranslate("GeneralSettings", "Original line above the translation")
        SettingSwitch {
            configKey: "live_show_source"
            Accessible.name: qsTranslate("GeneralSettings", "Show source text")
        }
    }

    SettingRow {
        resetKey: "live_show_meta"
        label: qsTranslate("GeneralSettings", "Show details line")
        description: qsTranslate("GeneralSettings", "Provider · latency · OCR confidence")
        SettingSwitch {
            configKey: "live_show_meta"
            Accessible.name: qsTranslate("GeneralSettings", "Show details line")
        }
    }

    SettingRow {
        resetKey: "live_show_pipeline"
        label: qsTranslate("GeneralSettings", "Show signal chain")
        description: qsTranslate("GeneralSettings", "Capture / OCR / translate latency row")
        SettingSwitch {
            configKey: "live_show_pipeline"
            Accessible.name: qsTranslate("GeneralSettings", "Show signal chain")
        }
    }
}
