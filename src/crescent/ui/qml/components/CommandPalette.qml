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
            { label: "Compare all providers", run: function() { App.compareAllProviders() } },
            { label: "Re-translate current line", run: function() { App.retranslateText(App.lastSrc) } },
            { label: "Speak current line", run: function() { App.speakCurrent() } },
            { label: "Look up word (Jisho)", run: function() { App.lookupWord(App.lastSrc) } },
            { label: "Send to Anki", run: function() { App.sendToAnki() } },
            { label: "Run diagnostics self-test", run: function() { App.runSelfTest() } }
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

    function refresh() {
        var needle = search.text.toLowerCase()
        if (needle === "") {
            filtered = allActions
            return
        }
        var out = []
        for (var i = 0; i < allActions.length; i++) {
            if (allActions[i].label.toLowerCase().indexOf(needle) >= 0)
                out.push(allActions[i])
        }
        filtered = out
    }

    onAboutToShow: {
        buildActions()
        search.text = ""
        refresh()
        list.currentIndex = 0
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

        AppTextField {
            id: search
            objectName: "commandSearch"
            Layout.fillWidth: true
            placeholderText: "Search pages, actions, profiles…"
            onTextChanged: root.refresh()
            Keys.onDownPressed: if (list) list.incrementCurrentIndex()
            Keys.onUpPressed: if (list) list.decrementCurrentIndex()
            Keys.onReturnPressed: {
                var action = root.filtered[list ? list.currentIndex : 0]
                if (action) {
                    action.run()
                    root.close()
                }
            }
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

            delegate: ItemDelegate {
                id: paletteDelegate
                width: ListView.view.width
                height: 34
                hoverEnabled: true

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
                    color: paletteDelegate.hovered
                           || (ListView.view ? ListView.view.currentIndex === index : false)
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
