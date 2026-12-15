import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "Labels.js" as Labels

ItemDelegate {
    id: root
    width: ListView.view ? ListView.view.width : 0
    // Height follows the three-line content (meta + source + translation).
    // A fixed 56 px row clipped the translation's descenders and let the
    // divider draw through the text.
    height: Math.max(68, contentColumn.implicitHeight + topPadding + bottomPadding)
    topPadding: 8
    bottomPadding: 8
    // Keep the last glyph clear of the overlay scrollbar thumb, and leave a
    // visible gap between the selected row's accent rule and the text.
    leftPadding: 12
    rightPadding: 12
    clip: true
    hoverEnabled: true
    activeFocusOnTab: true
    Accessible.role: Accessible.ListItem
    Accessible.name: (model.dst || "") + (model.src ? qsTr(", source: ") + model.src : "")
    Accessible.description: (model.time || "") + (model.provider ? ", " + model.provider : "")
                           + (model.edited ? qsTr(", edited") : "") + qsTr(". Enter or Space selects this line.")
    Accessible.checkable: true
    Accessible.checked: selected
    Accessible.focusable: true

    readonly property bool selected: ListView.view ? ListView.view.currentIndex === index : false

    function activate() {
        root.clicked()
    }
    Keys.onReturnPressed: function(event) {
        root.activate()
        event.accepted = true
    }
    Keys.onEnterPressed: function(event) {
        root.activate()
        event.accepted = true
    }

    function shortProvider(raw) {
        var s = String(raw || "").trim()
        if (!s) return ""
        var sep = s.indexOf("-")
        if (sep > 0) s = s.slice(0, sep)
        var col = s.indexOf(":")
        if (col > 0) s = s.slice(0, col)
        return s.toLowerCase()
    }

    onClicked: {
        if (ListView.view)
            ListView.view.currentIndex = index
    }

    background: Rectangle {
        color: root.selected || root.hovered ? Colors.colors.cardHover : "transparent"
        border.width: (root.activeFocus || (ListView.view && ListView.view.activeFocus && root.selected)) ? 2 : 0
        border.color: Colors.colors.accent
        Behavior on color {
            ColorAnimation {
                duration: Colors.motionDuration(120)
                easing.type: Easing.OutCubic
            }
        }

        // Selection is a left rule + lighter fill, not a full-accent wash.
        Rectangle {
            visible: root.selected
            width: 2
            height: parent.height - 12
            radius: 1
            color: Colors.colors.accent
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
        }

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            visible: !ListView.view || index < ListView.view.count - 1
            color: Colors.colors.divider
        }
    }

    contentItem: ColumnLayout {
        id: contentColumn
        spacing: 3

        RowLayout {
            Layout.fillWidth: true
            spacing: 6

            Text {
                text: model.time
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
                renderType: Text.NativeRendering
            }
            Text {
                visible: !!model.edited
                text: qsTr("edited")
                color: Colors.colors.accent
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
                renderType: Text.NativeRendering
            }
            Item { Layout.fillWidth: true }
            Text {
                text: {
                    var parts = []
                    var p = root.shortProvider(model.provider)
                    if (p) parts.push(p)
                    if (model.latency > 0) parts.push(model.latency + " ms")
                    return parts.join(" · ")
                }
                color: Colors.colors.textMuted
                font.family: Colors.monoFamily
                font.pixelSize: Colors.metrics.fontMicro
                renderType: Text.NativeRendering
                elide: Text.ElideRight
                Layout.maximumWidth: 130
            }
        }

        Text {
            text: model.src
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            elide: Text.ElideRight
            maximumLineCount: 1
            Layout.fillWidth: true
        }
        Text {
            text: model.dst
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontSmall
            elide: Text.ElideRight
            maximumLineCount: 1
            Layout.fillWidth: true
        }
    }
}
