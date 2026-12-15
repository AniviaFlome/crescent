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
    readonly property string srcLang: srcLangValue ? srcLangValue.toUpperCase() : qsTr("NOT SET")
    readonly property string dstLang: dstLangValue ? dstLangValue.toUpperCase() : qsTr("NOT SET")
    readonly property string languageChipText: (srcLangValue === "" && dstLangValue === "")
                                               ? qsTr("SET LANGUAGES")
                                               : (srcLang + " → " + dstLang)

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
            text: qsTr("CRESCENT")
            color: Colors.colors.accent
            font.family: Colors.displayFamily
            font.pixelSize: 15
            font.weight: Font.Bold
            font.letterSpacing: 1.4
            renderType: Text.NativeRendering
        }

        Rectangle {
            implicitWidth: 1
            implicitHeight: 18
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
            Accessible.name: qsTr("Active profile")
            Accessible.description: qsTr("Switch the active translation profile")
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
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.description: qsTr("Change source and target languages")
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
            focus: true
            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
            onOpened: headerSrcLangCombo.forceActiveFocus(Qt.TabFocusReason)

            background: Rectangle {
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 1
                border.color: Colors.colors.border
                Accessible.role: Accessible.Dialog
                Accessible.name: qsTr("Languages")
                Accessible.description: qsTr("Choose the source and target translation languages")
            }

            contentItem: ColumnLayout {
                spacing: 8

                Text {
                    Layout.fillWidth: true
                    text: qsTr("Languages")
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontBody
                    font.weight: Font.DemiBold
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("Source")
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                }
                AppComboBox {
                    id: headerSrcLangCombo
                    Layout.fillWidth: true
                    Accessible.name: qsTr("Source language")
                    model: {
                        var list = [qsTr("Not set"), qsTr("Auto")].concat(App.languages)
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
                    text: qsTr("Target")
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                }
                AppComboBox {
                    id: headerDstLangCombo
                    Layout.fillWidth: true
                    Accessible.name: qsTr("Target language")
                    model: {
                        var list = [qsTr("Not set")].concat(App.languages)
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
                    text: qsTr("Applies to ") + App.activeProfile
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontMicro
                }
            }
        }

        Item { Layout.fillWidth: true }

        AbstractButton {
            id: statusPill
            hoverEnabled: true
            implicitWidth: runningRow.implicitWidth + 22
            implicitHeight: Colors.metrics.chipHeight + 4
            activeFocusOnTab: true
            onClicked: App.togglePause()
            Accessible.role: Accessible.Button
            Accessible.name: App.running ? qsTr("Pause translation") : qsTr("Start translating")
            Accessible.description: qsTr("Toggle automatic translation")
            Accessible.focusable: true

            function activate() {
                statusPill.clicked()
            }
            Keys.onReturnPressed: function(event) {
                statusPill.activate()
                event.accepted = true
            }
            Keys.onEnterPressed: function(event) {
                statusPill.activate()
                event.accepted = true
            }
            ToolTip.visible: hovered
            ToolTip.delay: 350
            ToolTip.text: App.running ? qsTr("Click to pause translation") : qsTr("Click to start translating")

            background: Rectangle {
                radius: height / 2
                color: {
                    if (App.running)
                        return statusPill.hovered
                               ? Qt.rgba(Colors.colors.success.r, Colors.colors.success.g, Colors.colors.success.b, 0.22)
                               : Qt.rgba(Colors.colors.success.r, Colors.colors.success.g, Colors.colors.success.b, 0.13)
                    return statusPill.hovered ? Colors.colors.cardHover : Colors.colors.surface0
                }
                border.width: statusPill.visualFocus ? 2 : 0
                border.color: Colors.colors.accent
                Behavior on color {
                    ColorAnimation {
                        duration: Colors.motionDuration(120)
                        easing.type: Easing.OutCubic
                    }
                }
            }

            contentItem: RowLayout {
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
                        if (!App.running) return qsTr("Paused")
                        if (!App.busy || App.stage === "idle") return qsTr("Running")
                        return App.stage.charAt(0).toUpperCase() + App.stage.slice(1)
                    }
                    color: App.running ? Colors.colors.success : Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    font.weight: Font.Medium
                    renderType: Text.NativeRendering
                }
            }
        }
    }
}
