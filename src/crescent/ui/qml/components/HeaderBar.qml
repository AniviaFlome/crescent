import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Rectangle {
    id: root

    implicitHeight: Colors.metrics.appHeaderHeight
    color: Colors.colors.base
    Layout.fillWidth: true

    readonly property string srcLangValue: String(App.profileEditor.effectiveValues.src_lang || "")
    readonly property string dstLangValue: String(App.profileEditor.effectiveValues.dst_lang || "")
    readonly property string srcLang: srcLangValue ? srcLangValue.toUpperCase() : "NOT SET"
    readonly property string dstLang: dstLangValue ? dstLangValue.toUpperCase() : "NOT SET"
    readonly property string languageChipText: (srcLangValue === "" && dstLangValue === "")
                                               ? "SET LANGUAGES"
                                               : (srcLang + " → " + dstLang)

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
            id: profileSelector
            objectName: "liveProfileSelector"
            implicitHeight: 28
            Layout.preferredWidth: 168
            font.pixelSize: Colors.metrics.fontSmall
            model: App.profiles.names
            function syncIndex() {
                var idx = model ? model.indexOf(App.activeProfile) : -1
                currentIndex = Math.max(0, idx)
            }
            Component.onCompleted: syncIndex()
            onModelChanged: syncIndex()
            onActivated: App.switchProfile(model[currentIndex])
            Accessible.name: "Active profile"
            Connections {
                target: App
                function onStateChanged() { profileSelector.syncIndex() }
            }
        }

        LanguageChip {
            id: languageChip
            objectName: "languageChip"
            text: root.languageChipText
            Layout.maximumWidth: 220
            onClicked: languagePopup.open()
        }

        Popup {
            id: languagePopup
            objectName: "languagePopup"
            parent: languageChip
            x: 0
            y: languageChip.height + 6
            width: 280
            padding: 12
            modal: false
            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

            background: Rectangle {
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 1
                border.color: Colors.colors.border
            }

            contentItem: ColumnLayout {
                spacing: 8

                Text {
                    Layout.fillWidth: true
                    text: "Languages"
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontBody
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    text: "Source"
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                }
                AppComboBox {
                    id: headerSrcLangCombo
                    Layout.fillWidth: true
                    Accessible.name: "Source language"
                    model: {
                        var list = ["Not set", "Auto"].concat(App.languages)
                        var v = root.srcLangValue
                        if (v && v.toLowerCase() !== "auto" && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    function syncIndex() {
                        var v = root.srcLangValue
                        if (!v)
                            currentIndex = 0
                        else if (v.toLowerCase() === "auto")
                            currentIndex = 1
                        else
                            currentIndex = Math.max(0, model.indexOf(v))
                    }
                    Component.onCompleted: syncIndex()
                    onModelChanged: syncIndex()
                    onActivated: App.setActiveLanguage("src_lang",
                        currentIndex === 0 ? "" : (currentIndex === 1 ? "auto" : model[currentIndex]))
                    Connections {
                        target: App.profileEditor
                        function onValuesChanged() { headerSrcLangCombo.syncIndex() }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: "Target"
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                }
                AppComboBox {
                    id: headerDstLangCombo
                    Layout.fillWidth: true
                    Accessible.name: "Target language"
                    model: {
                        var list = ["Not set"].concat(App.languages)
                        var v = root.dstLangValue
                        if (v && list.indexOf(v) < 0)
                            list.push(v)
                        return list
                    }
                    function syncIndex() {
                        var v = root.dstLangValue
                        currentIndex = !v ? 0 : Math.max(0, model.indexOf(v))
                    }
                    Component.onCompleted: syncIndex()
                    onModelChanged: syncIndex()
                    onActivated: App.setActiveLanguage("dst_lang",
                        currentIndex === 0 ? "" : model[currentIndex])
                    Connections {
                        target: App.profileEditor
                        function onValuesChanged() { headerDstLangCombo.syncIndex() }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: "Applies to " + App.activeProfile
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontMicro
                }
            }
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
