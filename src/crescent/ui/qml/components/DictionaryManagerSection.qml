import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    Layout.fillWidth: true
    spacing: Colors.metrics.spacing12

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 1
        color: Colors.colors.divider
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Badge {
            text: App.dictJmdictAvailable
                  ? qsTranslate("GeneralSettings", "JMdict ready")
                  : qsTranslate("GeneralSettings", "JMdict missing")
            tone: App.dictJmdictAvailable ? "success" : "muted"
        }
        Text {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: App.dictJmdictDetail
            textFormat: Text.PlainText
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            elide: Text.ElideMiddle
        }
        AppButton {
            text: qsTranslate("GeneralSettings", "Refresh")
            iconName: "refresh-cw"
            variant: "ghost"
            compact: true
            enabled: !App.dictBusy
            onClicked: App.refreshDictStatus()
        }
        AppButton {
            objectName: "dictDownloadButton"
            text: App.dictBusy && App.dictOperation === "download"
                  ? qsTranslate("GeneralSettings", "Downloading…")
                  : (App.dictJmdictAvailable
                     ? qsTranslate("GeneralSettings", "Update")
                     : qsTranslate("GeneralSettings", "Download"))
            iconName: "download"
            variant: "secondary"
            compact: true
            loading: App.dictBusy && (App.dictOperation === "download"
                                      || App.dictOperation === "update")
            enabled: !App.dictBusy
            onClicked: App.dictJmdictAvailable ? App.updateJmdict()
                                               : App.downloadJmdict()
        }
    }

    Text {
        objectName: "dictErrorText"
        visible: App.dictError !== ""
        Layout.fillWidth: true
        text: App.dictError
        textFormat: Text.PlainText
        color: Colors.colors.warning
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        wrapMode: Text.Wrap
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 6
        visible: App.yomitanDictionaries.length > 0
        Text {
            text: qsTranslate("GeneralSettings", "Imported Yomitan dictionaries")
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
        }
        Repeater {
            model: App.yomitanDictionaries
            RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: (modelData.title || modelData.name || modelData.id || "")
                          + " · " + (modelData.entries || 0)
                          + qsTranslate("GeneralSettings", " entries")
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    elide: Text.ElideRight
                }
                AppButton {
                    text: qsTranslate("GeneralSettings", "Remove")
                    variant: "ghostDanger"
                    compact: true
                    enabled: !App.dictBusy
                    onClicked: App.removeYomitan(modelData.id || modelData.title || "")
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Text {
            Layout.fillWidth: true
            text: App.yomitanDictionaries.length === 0
                  ? qsTranslate("GeneralSettings", "No Yomitan dictionaries imported yet.")
                  : App.yomitanDictionaries.length
                    + qsTranslate("GeneralSettings", " imported dictionary files")
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            wrapMode: Text.Wrap
        }
        AppButton {
            objectName: "dictImportButton"
            text: App.dictBusy && App.dictOperation === "import"
                  ? qsTranslate("GeneralSettings", "Importing…")
                  : qsTranslate("GeneralSettings", "Import Yomitan ZIP…")
            iconName: "upload"
            variant: "secondary"
            compact: true
            loading: App.dictBusy && App.dictOperation === "import"
            enabled: !App.dictBusy
            onClicked: App.importYomitanDialog()
        }
    }
}
