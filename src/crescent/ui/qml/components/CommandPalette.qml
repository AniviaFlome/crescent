import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Popup {
    id: root
    objectName: "commandPalette"
    property var allActions: []
    property var filtered: []

    width: 560
    height: 400
    modal: true
    dim: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    anchors.centerIn: Overlay.overlay

    function buildActions() {
        allActions = [
            { label: "Go to Live", run: function() { App.setCurrentPage(0) } },
            { label: "Go to Profiles", run: function() { App.setCurrentPage(1) } },
            { label: "Go to History", run: function() { App.setCurrentPage(2) } },
            { label: "Go to Settings", run: function() { App.setCurrentPage(3) } },
            { label: "Go to Diagnostics", run: function() { App.setCurrentPage(4) } },
            { label: "OCR once", run: function() { App.ocrOnce() } },
            { label: "Pause / resume", run: function() { App.togglePause() } },
            { label: "Show / hide overlay", run: function() { App.toggleOverlay() } },
            { label: "Pick region", run: function() { App.pickRegion() } },
            { label: "Minimize window", run: function() { App.minimizeWindow() } },
            { label: "Auto-detect textbox", run: function() { App.autoDetectRegion() } },
            { label: "Clear context", run: function() { App.clearContext() } },
            { label: "Compare all providers", run: function() { App.setCurrentPage(0); App.compareAllProviders() } },
            { label: "Re-translate current line", run: function() { App.retranslateText(App.lastSrc) } },
            { label: "Speak current line", run: function() { App.speakCurrent() } },
            { label: "Look up word (Jisho)", run: function() { App.setCurrentPage(0); App.lookupWord(App.lastSrc) } },
            { label: "Send to Anki", run: function() { App.sendToAnki() } },
            { label: "Switch to OCR mode", run: function() { App.setInputMode("ocr") } },
            { label: "Switch to Text Hook mode", run: function() { App.setInputMode("hook") } },
            { label: "Switch to Clipboard Watch mode", run: function() { App.setInputMode("clipboard") } },
            { label: "Listen for --launch-hook games", run: function() { App.hookListenPreload() } },
            { label: "Detach hook", run: function() { App.hookDetach() } },
            { label: "Run diagnostics self-test", run: function() { App.setCurrentPage(4); App.runSelfTest() } }
        ]
        var names = App.profiles.names
        for (var i = 0; i < names.length; i++) {
            (function(name) {
                allActions.push({
                    label: "Switch profile: " + name,
                    run: function() { App.switchProfile(name) }
                })
            })(names[i])
        }
        filtered = allActions
    }

    function runSelected() {
        if (!list || list.currentIndex < 0 || list.currentIndex >= root.filtered.length)
            return
        var action = root.filtered[list.currentIndex]
        if (action) {
            action.run()
            root.close()
        }
    }

    function refresh() {
        var needle = search.text.toLowerCase().trim()
        if (needle === "") {
            filtered = allActions
        } else {
            var out = []
            for (var i = 0; i < allActions.length; i++) {
                if (allActions[i].label.toLowerCase().indexOf(needle) >= 0)
                    out.push(allActions[i])
            }
            filtered = out
        }
        if (list)
            list.currentIndex = filtered.length > 0 ? 0 : -1
    }

    onAboutToShow: {
        buildActions()
        search.text = ""
        refresh()
    }
    onOpened: search.forceActiveFocus()

    background: Rectangle {
        color: Colors.colors.mantle
        radius: Colors.metrics.radiusLg
        border.width: 1
        border.color: Colors.colors.border
    }

    contentItem: ColumnLayout {
        spacing: 8
        Keys.onDownPressed: if (list && list.count > 0) list.incrementCurrentIndex()
        Keys.onUpPressed: if (list && list.count > 0) list.decrementCurrentIndex()
        Keys.onReturnPressed: root.runSelected()
        Keys.onEnterPressed: root.runSelected()

        AppTextField {
            id: search
            objectName: "commandSearch"
            Layout.fillWidth: true
            placeholderText: "Search pages, actions, profiles…"
            onTextChanged: root.refresh()
            Keys.onDownPressed: if (list && list.count > 0) list.incrementCurrentIndex()
            Keys.onUpPressed: if (list && list.count > 0) list.decrementCurrentIndex()
            Keys.onReturnPressed: root.runSelected()
            Keys.onEnterPressed: root.runSelected()
        }

        ListView {
            id: list
            objectName: "commandResults"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: root.filtered
            currentIndex: 0
            spacing: 0

            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                text: "No matching commands"
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontBody
            }

            delegate: ItemDelegate {
                id: paletteDelegate
                width: ListView.view ? ListView.view.width : 0
                height: 34
                hoverEnabled: true
                onHoveredChanged: {
                    if (hovered && ListView.view)
                        ListView.view.currentIndex = index
                }

                contentItem: Text {
                    text: modelData.label
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontBody
                    leftPadding: 10
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                background: Rectangle {
                    radius: 4
                    color: (ListView.view ? ListView.view.currentIndex === index : false)
                           ? Colors.colors.cardHover : "transparent"
                    Behavior on color {
                        ColorAnimation { duration: 120; easing.type: Easing.OutCubic }
                    }
                    Rectangle {
                        anchors.bottom: parent.bottom
                        width: parent.width
                        height: 1
                        visible: !ListView.view || index < ListView.view.count - 1
                        color: Colors.colors.divider
                    }
                }
                onClicked: {
                    modelData.run()
                    root.close()
                }
            }
        }
    }
}
