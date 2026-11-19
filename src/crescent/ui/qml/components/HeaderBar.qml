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

    component StatBlock: ColumnLayout {
        id: block
        property string label: ""
        property string value: "—"
        property color valueColor: Colors.colors.textPrimary
        spacing: 0

        Text {
            text: block.label
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontMicro
            font.weight: Font.Bold
            font.letterSpacing: 0.8
            renderType: Text.NativeRendering
            Layout.alignment: Qt.AlignHCenter
        }
        Text {
            text: block.value
            color: block.valueColor
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontChip
            font.weight: Font.Bold
            renderType: Text.NativeRendering
            Layout.alignment: Qt.AlignHCenter
        }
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
        spacing: 12

        IconImage {
            name: "moon"
            color: Colors.colors.accent
            size: 16
        }
        Text {
            text: "CRESCENT"
            color: Colors.colors.accent
            font.family: Colors.displayFamily
            font.pixelSize: 15
            font.weight: Font.Bold
            font.letterSpacing: 1.5
            renderType: Text.NativeRendering
        }
        Text {
            text: "v" + App.version
            color: Colors.colors.textMuted
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontChip
            renderType: Text.NativeRendering
            Layout.leftMargin: 2
        }

        Rectangle {
            implicitWidth: 1
            implicitHeight: 20
            color: Colors.colors.border
            Layout.leftMargin: 4
        }

        AppComboBox {
            objectName: "liveProfileSelector"
            implicitHeight: 28
            Layout.preferredWidth: 168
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

        // Reference: bare two-line stat blocks, no chip chrome.
        StatBlock {
            label: "LATENCY"
            value: App.lastLatencyMs > 0 ? App.lastLatencyMs + " ms" : "—"
            visible: root.width >= 1000
            Layout.alignment: Qt.AlignVCenter
        }
        StatBlock {
            label: "DROPPED"
            value: String(App.stats.dropped)
            valueColor: App.stats.dropped > 0 ? Colors.colors.warning
                                              : Colors.colors.textPrimary
            Layout.alignment: Qt.AlignVCenter
            Layout.leftMargin: 16
        }

        Rectangle {
            implicitWidth: runningRow.implicitWidth + 20
            implicitHeight: Colors.metrics.chipHeight + 2
            radius: height / 2
            color: App.running
                   ? Qt.rgba(Colors.colors.success.r, Colors.colors.success.g,
                             Colors.colors.success.b, 0.13)
                   : Colors.colors.surface0

            RowLayout {
                id: runningRow
                anchors.centerIn: parent
                spacing: 6

                Rectangle {
                    implicitWidth: 6
                    implicitHeight: 6
                    radius: 3
                    color: App.running ? Colors.colors.success : Colors.colors.overlay1
                }
                Text {
                    text: {
                        if (!App.running) return "PAUSED"
                        return App.busy ? App.stage.toUpperCase() : "RUNNING"
                    }
                    color: App.running ? Colors.colors.success : Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    font.weight: Font.Bold
                    font.letterSpacing: 0.8
                    renderType: Text.NativeRendering
                }
            }
        }
    }
}
