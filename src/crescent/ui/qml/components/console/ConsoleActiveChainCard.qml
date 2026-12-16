import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import ".."

Card {
    id: root
    objectName: "activeChainCard"
    readonly property var activeChain: App.activeChain || []

    Layout.fillWidth: true
    padding: 14
    cardColor: Colors.colors.mantle

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Text {
            Layout.fillWidth: true
            text: qsTranslate("ConsolePage", "Active chain")
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            font.weight: Font.DemiBold
        }
        Badge {
            visible: App.settings.dirty
            text: qsTranslate("ConsolePage", "Draft unsaved")
            tone: "warning"
        }
        AppButton {
            text: qsTranslate("ConsolePage", "Edit")
            variant: "ghost"
            compact: true
            onClicked: {
                App.setCurrentPage(3)
                App.setSettingsPage(3)
            }
        }
    }

    Text {
        visible: root.activeChain.length === 0
        Layout.fillWidth: true
        text: qsTranslate("ConsolePage", "No active providers")
        color: Colors.colors.textMuted
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
    }

    Repeater {
        model: root.activeChain
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                text: modelData.position + "."
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
                Layout.alignment: Qt.AlignTop
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 0
                Text {
                    Layout.fillWidth: true
                    text: modelData.name
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: modelData.type + (modelData.model ? " · " + modelData.model : "")
                    color: Colors.colors.textMuted
                    font.family: Colors.monoFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    elide: Text.ElideRight
                }
            }
        }
    }

    Text {
        visible: App.settings.dirty
        Layout.fillWidth: true
        text: qsTranslate("ConsolePage", "Settings changed — save Settings to apply the draft chain.")
        color: Colors.colors.warning
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontMicro
        wrapMode: Text.Wrap
    }
}
