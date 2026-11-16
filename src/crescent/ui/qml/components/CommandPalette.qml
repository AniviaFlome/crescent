import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Popup {
    id: root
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
            { label: "Auto-detect textbox", run: function() { App.autoDetectRegion() } },
            { label: "Clear context", run: function() { App.clearContext() } },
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

    function open() {
        visible = true
        if (search) {
            search.text = ""
            search.forceActiveFocus()
        }
        refresh()
        if (list)
            list.currentIndex = 0
    }

    onVisibleChanged: {
        if (visible) {
            if (search)
                search.forceActiveFocus()
            if (list)
                list.currentIndex = 0
        }
    }

    Component.onCompleted: buildActions()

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
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: root.filtered
            currentIndex: 0
            spacing: 2

            delegate: ItemDelegate {
                id: paletteDelegate
                width: ListView.view.width
                height: 36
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
                    radius: 6
                    color: paletteDelegate.hovered
                           || (ListView.view ? ListView.view.currentIndex === index : false)
                           ? Colors.colors.cardHover : "transparent"
                }
                onClicked: {
                    modelData.run()
                    root.close()
                }
            }
        }
    }
}
