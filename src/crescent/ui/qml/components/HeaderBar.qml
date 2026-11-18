import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root

    implicitHeight: Colors.metrics.appHeaderHeight
    color: Colors.colors.base
    Layout.fillWidth: true

    readonly property string srcLang: {
        var v = App.profileEditor.values.src_lang
        if (!v) v = App.settings.values.src_lang
        return (v || "auto").toUpperCase()
    }
    readonly property string dstLang: {
        var v = App.profileEditor.values.dst_lang
        if (!v) v = App.settings.values.dst_lang
        return (v || "auto").toUpperCase()
    }

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Colors.colors.border
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        spacing: 10

        IconImage {
            name: "moon"
            color: Colors.colors.accent
            size: 18
        }
        Text {
            text: "CRESCENT"
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: 13
            font.weight: Font.Bold
            font.letterSpacing: 1.5
        }
        Text {
            text: "v" + App.version
            color: Colors.colors.textMuted
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontChip
        }

        Rectangle {
            implicitWidth: 1
            implicitHeight: 20
            color: Colors.colors.surface2
        }

        AppComboBox {
            objectName: "liveProfileSelector"
            implicitHeight: 30
            Layout.preferredWidth: 170
            font.pixelSize: Colors.metrics.fontSmall
            model: App.profiles.names
            currentIndex: Math.max(0, model.indexOf(App.activeProfile))
            onActivated: App.switchProfile(model[currentIndex])
            Accessible.name: "Active profile"
        }

        ChipLabel {
            iconName: "languages"
            text: root.srcLang + " → " + root.dstLang
        }

        Item { Layout.fillWidth: true }

        StatChip {
            iconName: "zap"
            label: "LATENCY"
            value: App.lastLatencyMs > 0 ? App.lastLatencyMs + " ms" : "—"
            visible: App.lastLatencyMs > 0
        }
        StatChip {
            iconName: "arrow-down"
            label: "DROPPED"
            value: App.stats.dropped > 0 ? String(App.stats.dropped) : "0"
            valueColor: App.stats.dropped > 0 ? Colors.colors.warning : Colors.colors.textPrimary
        }
        Rectangle {
            implicitWidth: runningText.implicitWidth + 26
            implicitHeight: Colors.metrics.chipHeight
            radius: height / 2
            color: App.running ? Colors.colors.success : Colors.colors.surface0

            RowLayout {
                id: runningText
                anchors.centerIn: parent
                spacing: 6

                Rectangle {
                    implicitWidth: 7
                    implicitHeight: 7
                    radius: 3.5
                    color: App.running ? Colors.colors.crust : Colors.colors.overlay1
                }
                Text {
                    text: {
                        if (!App.running) return "PAUSED"
                        return App.busy ? App.stage.toUpperCase() : "RUNNING"
                    }
                    color: App.running ? Colors.colors.crust : Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    font.weight: Font.Bold
                    font.letterSpacing: 1
                }
            }
        }
    }
}
