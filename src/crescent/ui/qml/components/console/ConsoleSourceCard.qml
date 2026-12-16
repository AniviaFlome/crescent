import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import ".."

Card {
    Layout.fillWidth: true
    padding: 14
    cardColor: Colors.colors.mantle

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Text {
            Layout.fillWidth: true
            text: qsTranslate("ConsolePage", "Source")
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            font.weight: Font.DemiBold
        }
        ChipLabel {
            text: App.inputMode === "clipboard"
                  ? (App.running ? qsTranslate("ConsolePage", "Clipboard watch") : qsTranslate("ConsolePage", "Clipboard"))
                  : ((App.inputMode === "hook" || App.hookAttached)
                     ? (App.hookAttached ? qsTranslate("ConsolePage", "Hook attached") : qsTranslate("ConsolePage", "Hook ready"))
                     : (App.regionValid ? qsTranslate("ConsolePage", "Region locked") : qsTranslate("ConsolePage", "No region")))
            tone: App.inputMode === "clipboard"
                  ? (App.running ? "accent" : "muted")
                  : ((App.inputMode === "hook" || App.hookAttached)
                     ? (App.hookAttached ? "accent" : "muted")
                     : (App.regionValid ? "accent" : "muted"))
            iconName: App.inputMode === "clipboard"
                      ? (App.running ? "check" : "copy")
                      : ((App.inputMode === "hook" || App.hookAttached)
                         ? (App.hookAttached ? "check" : "terminal")
                         : (App.regionValid ? "check" : "crosshair"))
        }
    }

    Text {
        Layout.fillWidth: true
        text: {
            if (App.inputMode === "clipboard") {
                return App.running
                       ? qsTranslate("ConsolePage", "Watching clipboard for new text")
                       : qsTranslate("ConsolePage", "Press Start translating to watch clipboard")
            }
            if (App.inputMode === "hook" || App.hookAttached) {
                if (!App.hookAttached)
                    return qsTranslate("ConsolePage", "Attach a game in Profiles → Game & Hooks")
                var hp = [App.hookBackendActive || qsTranslate("ConsolePage", "Hook"),
                          App.hookStatusText === "detached" ? qsTranslate("ConsolePage", "Detached") : App.hookStatusText]
                if (App.hookSelectedName) hp.push(App.hookSelectedName)
                return hp.join(" · ")
            }
            if (!App.regionValid)
                return qsTranslate("ConsolePage", "No capture region selected")
            var parts = [App.regionText]
            if (App.captureBackend) parts.push(App.captureBackend)
            if (App.ocrEngine) parts.push(App.ocrEngine)
            if (App.portalPinned)
                parts.push(qsTranslate("ConsolePage", "pinned: ") + (App.portalSourceTitle || App.portalSourceType || qsTranslate("ConsolePage", "window")))
            return parts.join(" · ")
        }
        color: Colors.colors.textMuted
        font.family: Colors.monoFamily
        font.pixelSize: Colors.metrics.fontCaption
        wrapMode: Text.Wrap
    }

    RowLayout {
        Layout.fillWidth: true
        visible: (App.hookAttached && App.hookThreadCount > 0)
                 || (App.wayland && App.portalAvailable && !App.portalPinned && App.inputMode !== "hook" && !App.hookAttached)
        spacing: 8

        AppButton {
            id: liveThreadsButton
            visible: App.hookAttached && App.hookThreadCount > 0
            text: qsTranslate("ConsolePage", "Threads: ") + App.hookThreadCount
            variant: "secondary"
            compact: true
            onClicked: liveThreadsPopup.open()
        }

        Popup {
            id: liveThreadsPopup
            parent: liveThreadsButton
            x: -160
            y: liveThreadsButton.height + 6
            width: 340
            padding: 8
            modal: false
            focus: true
            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
            onOpened: liveThreadsList.forceActiveFocus(Qt.TabFocusReason)

            background: Rectangle {
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 1
                border.color: Colors.colors.border
                Accessible.role: Accessible.Dialog
                Accessible.name: qsTranslate("ConsolePage", "Hook threads")
                Accessible.description: qsTranslate("ConsolePage", "Select a thread to attach; activate the circle to multi-select")
            }

            contentItem: ColumnLayout {
                spacing: 6
                Text {
                    text: qsTranslate("ConsolePage", "Select hook thread; click ●/○ to multi-select")
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    Layout.fillWidth: true
                }
                ListView {
                    id: liveThreadsList
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(240, contentHeight)
                    clip: true
                    focus: true
                    activeFocusOnTab: true
                    currentIndex: 0
                    Accessible.role: Accessible.List
                    Accessible.name: qsTranslate("ConsolePage", "Hook threads")
                    model: App.hookThreads
                    ScrollBar.vertical: AppScrollBar {}
                    delegate: ItemDelegate {
                        width: ListView.view ? ListView.view.width : 0
                        height: 40
                        hoverEnabled: true
                        activeFocusOnTab: true
                        Accessible.role: Accessible.ListItem
                        Accessible.name: model.name + (model.selected ? qsTranslate("ConsolePage", ", selected") : qsTranslate("ConsolePage", ", not selected"))
                        Accessible.description: model.preview || ""
                        Accessible.checkable: true
                        Accessible.checked: !!model.selected
                        Accessible.focusable: true
                        onClicked: App.selectHookThread(model.threadId, false)
                        Keys.onReturnPressed: function(event) {
                            App.selectHookThread(model.threadId, false)
                            event.accepted = true
                        }
                        Keys.onEnterPressed: function(event) {
                            App.selectHookThread(model.threadId, false)
                            event.accepted = true
                        }
                        background: Rectangle {
                            radius: 4
                            color: model.selected ? Colors.colors.accentFaint
                                 : (parent.hovered ? Colors.colors.cardHover : "transparent")
                        }
                        contentItem: ColumnLayout {
                            spacing: 1
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                AbstractButton {
                                    implicitWidth: 16
                                    implicitHeight: 16
                                    activeFocusOnTab: true
                                    onClicked: App.selectHookThread(model.threadId, true)
                                    Accessible.role: Accessible.CheckBox
                                    Accessible.name: qsTranslate("ConsolePage", "Multi-select thread ") + model.name
                                    Accessible.checkable: true
                                    Accessible.checked: !!model.selected
                                    Accessible.focusable: true
                                    function activate() {
                                        clicked()
                                    }
                                    Keys.onReturnPressed: function(event) {
                                        activate()
                                        event.accepted = true
                                    }
                                    Keys.onEnterPressed: function(event) {
                                        activate()
                                        event.accepted = true
                                    }
                                    contentItem: Text {
                                        text: model.selected ? "●" : "○"
                                        color: model.selected ? Colors.colors.accent : Colors.colors.textMuted
                                        font.family: Colors.monoFamily
                                        font.pixelSize: Colors.metrics.fontMicro
                                        horizontalAlignment: Text.AlignHCenter
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                }
                                Text {
                                    text: model.name + "  ×" + model.count
                                    color: model.selected ? Colors.colors.accent : Colors.colors.textPrimary
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                            Text {
                                text: model.preview || ""
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                    }
                }
            }
        }

        AppButton {
            visible: App.wayland && App.portalAvailable && !App.portalPinned && App.inputMode !== "hook" && !App.hookAttached
            text: qsTranslate("ConsolePage", "Pin window")
            iconName: "monitor"
            variant: "secondary"
            compact: true
            onClicked: App.selectPortalWindow()
        }
    }
}
