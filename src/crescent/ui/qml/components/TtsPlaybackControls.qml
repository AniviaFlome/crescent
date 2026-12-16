import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    Layout.fillWidth: true
    spacing: Colors.metrics.spacing12

    SettingRow {
        resetKey: "tts_duck_audio"
        label: qsTranslate("GeneralSettings", "Duck game audio")
        description: qsTranslate("GeneralSettings", "Temporarily lower other PipeWire/PulseAudio streams while speaking")
        SettingSwitch {
            configKey: "tts_duck_audio"
            Accessible.name: qsTranslate("GeneralSettings", "Duck game audio")
        }
    }
    SettingRow {
        visible: Boolean(App.settings.values.tts_duck_audio)
        resetKey: "tts_duck_volume"
        label: qsTranslate("GeneralSettings", "Ducked volume")
        description: qsTranslate("GeneralSettings", "Target volume percentage for other apps during TTS")
        SettingSpinBox {
            configKey: "tts_duck_volume"
            from: 10; to: 90
            Accessible.name: qsTranslate("GeneralSettings", "Ducked volume")
            textFromValue: function(value, locale) { return value + "%" }
            valueFromText: function(text, locale) {
                var parsed = parseInt(String(text).replace(/[^\d]/g, ""), 10)
                return isFinite(parsed) ? parsed : value
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        AppButton {
            objectName: "ttsSpeakTestButton"
            text: App.ttsSpeaking
                  ? qsTranslate("GeneralSettings", "Speaking…")
                  : qsTranslate("GeneralSettings", "Speak test")
            iconName: "play"
            loading: App.ttsSpeaking
            onClicked: App.speakText("test")
        }
        AppButton {
            objectName: "ttsStopButton"
            text: qsTranslate("GeneralSettings", "Stop")
            variant: "ghost"
            onClicked: App.stopSpeaking()
        }
        Item { Layout.fillWidth: true }
    }
}
