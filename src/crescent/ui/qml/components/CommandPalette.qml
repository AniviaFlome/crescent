import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Popup {
    id: root
    objectName: "commandPalette"
    property var allActions: []
    property var filtered: []

    width: 580
    height: 440
    padding: 12
    modal: true
    dim: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    anchors.centerIn: Overlay.overlay
    property Item previousFocus: null

    onAboutToShow: {
        buildActions()
        search.text = ""
        refresh()
    }
    onOpened: search.forceActiveFocus()
    onClosed: {
        if (previousFocus && previousFocus.visible)
            previousFocus.forceActiveFocus(Qt.OtherFocusReason)
        previousFocus = null
    }

    function escapeHtml(text) {
        return String(text || "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
    }

    function matchAction(action, needle) {
        var label = String(action.label || "")
        var category = String(action.category || "")
        if (needle === "")
            return { score: 0, indices: [] }

        var lower = label.toLowerCase()
        var pos = lower.indexOf(needle)
        if (pos >= 0) {
            var idx = []
            for (var k = 0; k < needle.length; k++)
                idx.push(pos + k)
            var boundary = pos === 0 || " :/-".indexOf(lower.charAt(pos - 1)) >= 0
            var score = (pos === 0 ? 300 : (boundary ? 220 : 150)) - label.length * 0.01
            return { score: score, indices: idx }
        }

        // Fuzzy subsequence match across the label.
        var fuzzy = []
        var q = 0
        var runBonus = 0
        var lastHit = -2
        for (var i = 0; i < lower.length && q < needle.length; i++) {
            if (lower.charAt(i) === needle.charAt(q)) {
                fuzzy.push(i)
                if (i === lastHit + 1)
                    runBonus += 6
                if (i === 0 || " :/-".indexOf(lower.charAt(i - 1)) >= 0)
                    runBonus += 8
                lastHit = i
                q++
            }
        }
        if (q === needle.length)
            return { score: 50 + runBonus - (fuzzy[fuzzy.length - 1] - fuzzy[0]) * 0.25, indices: fuzzy }

        if (category.toLowerCase().indexOf(needle) >= 0)
            return { score: 10, indices: [] }

        return null
    }

    function highlightLabel(label, indices, accentHex) {
        var text = String(label || "")
        if (!indices || indices.length === 0)
            return escapeHtml(text)
        var hit = {}
        for (var i = 0; i < indices.length; i++)
            hit[indices[i]] = true
        var out = ""
        var inMatch = false
        var chunk = ""
        for (var c = 0; c < text.length; c++) {
            var isHit = !!hit[c]
            if (isHit !== inMatch) {
                if (chunk.length > 0) {
                    out += inMatch
                           ? ("<font color=\"" + accentHex + "\"><b>" + escapeHtml(chunk) + "</b></font>")
                           : escapeHtml(chunk)
                    chunk = ""
                }
                inMatch = isHit
            }
            chunk += text.charAt(c)
        }
        if (chunk.length > 0) {
            out += inMatch
                   ? ("<font color=\"" + accentHex + "\"><b>" + escapeHtml(chunk) + "</b></font>")
                   : escapeHtml(chunk)
        }
        return out
    }

    function buildActions() {
        var sc = App.shortcuts || {}
        allActions = [
            { label: "Go to Live", category: "Navigate", shortcut: "", run: function() { App.setCurrentPage(0) } },
            { label: "Go to Profiles", category: "Navigate", shortcut: "", run: function() { App.setCurrentPage(1) } },
            { label: "Go to History", category: "Navigate", shortcut: "", run: function() { App.setCurrentPage(2) } },
            { label: "Go to Settings", category: "Navigate", shortcut: "", run: function() { App.setCurrentPage(3) } },
            { label: "Go to Diagnostics", category: "Navigate", shortcut: "", run: function() { App.setCurrentPage(4) } },
            { label: "Open setup wizard", category: "Navigate", shortcut: "", run: function() { App.resetOnboarding() } },
            { label: "Quick translate", category: "Translate", shortcut: "", run: function() { App.openQuickTranslate() } },
            { label: "OCR once", category: "Capture", shortcut: sc.capture || "", run: function() { App.ocrOnce() } },
            { label: "Pause / resume", category: "Capture", shortcut: sc.pause || "", run: function() { App.togglePause() } },
            { label: "Show / hide overlay", category: "Overlay", shortcut: sc.overlay || "", run: function() { App.toggleOverlay() } },
            { label: "Overlay quick controls", category: "Overlay", shortcut: "", run: function() { App.setCurrentPage(0); App.openOverlayQuickControls() } },
            { label: "Overlay font larger", category: "Overlay", shortcut: "", run: function() { App.adjustOverlayFont(1) } },
            { label: "Overlay font smaller", category: "Overlay", shortcut: "", run: function() { App.adjustOverlayFont(-1) } },
            { label: "Overlay position above", category: "Overlay", shortcut: "", run: function() { App.setOverlayAnchor("above") } },
            { label: "Overlay position below", category: "Overlay", shortcut: "", run: function() { App.setOverlayAnchor("below") } },
            { label: "Overlay position top", category: "Overlay", shortcut: "", run: function() { App.setOverlayAnchor("top") } },
            { label: "Overlay position bottom", category: "Overlay", shortcut: "", run: function() { App.setOverlayAnchor("bottom") } },
            { label: "Pick region", category: "Capture", shortcut: sc.region || "", run: function() { App.pickRegion() } },
            { label: "Minimize window", category: "Window", shortcut: sc.minimize || "", run: function() { App.minimizeWindow() } },
            { label: "Auto-detect textbox", category: "Capture", shortcut: "", run: function() { App.autoDetectRegion() } },
            { label: "Clear context", category: "Translate", shortcut: "", run: function() { App.clearContext() } },
            { label: "Compare all providers", category: "Translate", shortcut: "", run: function() { App.setCurrentPage(0); App.compareAllProviders() } },
            { label: "Re-translate current line", category: "Translate", shortcut: "", run: function() { App.retranslateText(App.lastSrc) } },
            { label: "Speak current line", category: "Translate", shortcut: "", run: function() { App.speakCurrent() } },
            { label: "Look up word (dictionary)", category: "Translate", shortcut: "", run: function() { App.setCurrentPage(0); App.openDictionaryPanel(); App.lookupWord(App.lastSrc) } },
            { label: "Open dictionary & offline dictionaries", category: "Translate", shortcut: "", run: function() { App.setCurrentPage(0); App.openDictionaryPanel() } },
            { label: "Send to Anki", category: "Translate", shortcut: "", run: function() { App.sendToAnki() } },
            { label: "Test Anki connection", category: "Translate", shortcut: "", run: function() { App.testAnkiConnection() } },
            { label: "Switch to OCR mode", category: "Input", shortcut: "", run: function() { App.setInputMode("ocr") } },
            { label: "Switch to Text Hook mode", category: "Input", shortcut: "", run: function() { App.setInputMode("hook") } },
            { label: "Switch to Clipboard Watch mode", category: "Input", shortcut: "", run: function() { App.setInputMode("clipboard") } },
            { label: "Listen for --launch-hook games", category: "Input", shortcut: "", run: function() { App.hookListenPreload() } },
            { label: "Detach hook", category: "Input", shortcut: "", run: function() { App.hookDetach() } }
        ]
        var names = App.profiles.names || []
        for (var i = 0; i < names.length; i++) {
            (function(name) {
                allActions.push({
                    label: "Switch profile: " + name,
                    category: "Profile",
                    shortcut: "",
                    run: function() { App.switchProfile(name) }
                })
            })(names[i])
        }
        filtered = allActions.map(function(a) {
            return {
                label: a.label,
                category: a.category,
                shortcut: a.shortcut,
                run: a.run,
                indices: []
            }
        })
    }

    function moveSelection(delta) {
        if (!list || list.count <= 0)
            return
        var cur = list.currentIndex
        var next = cur < 0 ? 0 : (cur + delta) % list.count
        if (next < 0)
            next += list.count
        list.currentIndex = next
        list.positionViewAtIndex(next, ListView.Contain)
    }

    function jumpSelection(targetIndex) {
        if (!list || list.count <= 0)
            return
        var clamped = Math.max(0, Math.min(list.count - 1, targetIndex))
        list.currentIndex = clamped
        list.positionViewAtIndex(clamped, ListView.Contain)
    }

    function handleNavigationKey(event) {
        var ctrl = !!(event.modifiers & Qt.ControlModifier)
        if (event.key === Qt.Key_Down || event.key === Qt.Key_Tab
                || (ctrl && (event.key === Qt.Key_N || event.key === Qt.Key_J))) {
            root.moveSelection(1)
            event.accepted = true
            return true
        }
        if (event.key === Qt.Key_Up || event.key === Qt.Key_Backtab
                || (ctrl && (event.key === Qt.Key_P || event.key === Qt.Key_K))) {
            root.moveSelection(-1)
            event.accepted = true
            return true
        }
        if (event.key === Qt.Key_PageDown) {
            root.jumpSelection((list.currentIndex < 0 ? 0 : list.currentIndex) + 8)
            event.accepted = true
            return true
        }
        if (event.key === Qt.Key_PageUp) {
            root.jumpSelection((list.currentIndex < 0 ? 0 : list.currentIndex) - 8)
            event.accepted = true
            return true
        }
        if (event.key === Qt.Key_Home && (ctrl || search.text.length === 0)) {
            root.jumpSelection(0)
            event.accepted = true
            return true
        }
        if (event.key === Qt.Key_End && (ctrl || search.text.length === 0)) {
            root.jumpSelection(list.count - 1)
            event.accepted = true
            return true
        }
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            root.runSelected()
            event.accepted = true
            return true
        }
        if (event.key === Qt.Key_Escape) {
            root.close()
            event.accepted = true
            return true
        }
        return false
    }

    function runSelected() {
        if (!list || list.currentIndex < 0 || list.currentIndex >= root.filtered.length)
            return
        var action = root.filtered[list.currentIndex]
        if (action) {
            root.close()
            action.run()
        }
    }

    function refresh() {
        var needle = search.text.toLowerCase().trim()
        var out = []
        if (needle === "") {
            for (var i = 0; i < allActions.length; i++) {
                var base = allActions[i]
                out.push({
                    label: base.label,
                    category: base.category,
                    shortcut: base.shortcut,
                    run: base.run,
                    indices: [],
                    score: 0
                })
            }
        } else {
            for (var j = 0; j < allActions.length; j++) {
                var act = allActions[j]
                var hit = matchAction(act, needle)
                if (hit !== null) {
                    out.push({
                        label: act.label,
                        category: act.category,
                        shortcut: act.shortcut,
                        run: act.run,
                        indices: hit.indices,
                        score: hit.score
                    })
                }
            }
            out.sort(function(a, b) { return b.score - a.score })
        }
        filtered = out
        if (list) {
            list.currentIndex = out.length > 0 ? 0 : -1
            if (out.length > 0)
                list.positionViewAtBeginning()
        }
    }

    background: Rectangle {
        color: Colors.colors.mantle
        radius: Colors.metrics.radiusLg
        border.width: 1
        border.color: Colors.colors.borderStrong
        Accessible.role: Accessible.Dialog
        Accessible.name: "Command palette"
        Accessible.description: "Search pages, actions, and profiles. Use arrow keys to navigate, Enter to run, and Escape to close."
    }

    contentItem: ColumnLayout {
        spacing: 8
        Keys.onPressed: function(event) { root.handleNavigationKey(event) }

        AppTextField {
            id: search
            objectName: "commandSearch"
            Layout.fillWidth: true
            placeholderText: "Search pages, actions, profiles…"
            onTextChanged: root.refresh()
            Keys.onPressed: function(event) { root.handleNavigationKey(event) }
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
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}
            Accessible.role: Accessible.List
            Accessible.name: "Commands"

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
                required property var modelData
                required property int index
                readonly property bool isCurrent: ListView.isCurrentItem

                width: list.width
                height: 36
                leftPadding: 12
                rightPadding: 12
                topPadding: 0
                bottomPadding: 0
                hoverEnabled: true
                focusPolicy: Qt.NoFocus
                Accessible.role: Accessible.ListItem
                Accessible.name: (paletteDelegate.modelData.category || "") !== ""
                                ? paletteDelegate.modelData.label + ", " + paletteDelegate.modelData.category
                                : paletteDelegate.modelData.label
                Accessible.description: (paletteDelegate.modelData.shortcut || "") !== ""
                                        ? "Shortcut " + paletteDelegate.modelData.shortcut
                                        : ""
                Accessible.checkable: true
                Accessible.checked: paletteDelegate.isCurrent
                Accessible.focusable: true

                HoverHandler {
                    onPointChanged: {
                        if (hovered && list.currentIndex !== paletteDelegate.index)
                            list.currentIndex = paletteDelegate.index
                    }
                }

                contentItem: RowLayout {
                    spacing: 8

                    Text {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: root.highlightLabel(
                                  paletteDelegate.modelData.label,
                                  paletteDelegate.modelData.indices,
                                  Colors.colors.accent)
                        textFormat: Text.StyledText
                        color: paletteDelegate.isCurrent
                               ? Colors.colors.textPrimary
                               : Colors.colors.textSecondary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontBody
                        font.weight: paletteDelegate.isCurrent ? Font.Medium : Font.Normal
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }

                    Text {
                        visible: (paletteDelegate.modelData.category || "") !== ""
                        text: paletteDelegate.modelData.category || ""
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontMicro
                        verticalAlignment: Text.AlignVCenter
                    }

                    KeycapChip {
                        visible: (paletteDelegate.modelData.shortcut || "") !== ""
                        key: paletteDelegate.modelData.shortcut || ""
                    }
                }

                background: Rectangle {
                    radius: Colors.metrics.radiusSm
                    color: paletteDelegate.isCurrent
                           ? Colors.colors.cardHover
                           : (paletteDelegate.hovered ? Colors.colors.accentFaint : "transparent")
                    Behavior on color {
                        ColorAnimation {
                            duration: Colors.motionDuration(90)
                            easing.type: Easing.OutCubic
                        }
                    }

                    Rectangle {
                        visible: paletteDelegate.isCurrent
                        width: 2
                        height: parent.height - 10
                        radius: 1
                        color: Colors.colors.accent
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Rectangle {
                        anchors.bottom: parent.bottom
                        width: parent.width
                        height: 1
                        visible: paletteDelegate.index < list.count - 1
                        color: Colors.colors.divider
                    }
                }

                onClicked: {
                    list.currentIndex = paletteDelegate.index
                    root.runSelected()
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 1
            color: Colors.colors.border
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 12

            Text {
                text: "↑↓ / Tab navigate  ·  ↵ run  ·  PgUp/PgDn jump  ·  Esc close"
                color: Colors.colors.textMuted
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontMicro
                Layout.fillWidth: true
                elide: Text.ElideRight
            }

            Text {
                text: list.count + (list.count === 1 ? " command" : " commands")
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
            }
        }
    }
}
