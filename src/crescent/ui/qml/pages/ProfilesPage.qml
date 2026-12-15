import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page
    property int activeTab: 0
    Accessible.name: qsTr("Profiles")

    function focusSubTab(idx) {
        var count = 4
        var next = ((idx % count) + count) % count
        page.activeTab = next
        var item = profileSubTabs.itemAt(next)
        if (item)
            item.forceActiveFocus(Qt.TabFocusReason)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: Colors.metrics.spacing16
        anchors.topMargin: Colors.metrics.spacing16
        anchors.bottomMargin: Colors.metrics.spacing16
        anchors.rightMargin: 0
        spacing: Colors.metrics.spacing16

        PageHeader {
            Layout.rightMargin: Colors.metrics.spacing16
            title: qsTr("Profiles")
            subtitle: qsTr("Capture regions and per-game overrides.")

            AppButton {
                text: qsTr("New profile")
                iconName: "plus"
                onClicked: newDialog.open()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.preferredWidth: page.width < 900 ? 200 : 240
                Layout.fillHeight: true
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 0

                ListView {
                    id: profilesList
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    spacing: 0
                    focus: true
                    activeFocusOnTab: true
                    keyNavigationEnabled: true
                    Accessible.role: Accessible.List
                    Accessible.name: qsTr("Profiles")
                    Accessible.description: qsTr("Use arrow keys to select, Enter or Space to switch, Ctrl+Up and Ctrl+Down to reorder")
                    model: App.profiles
                    ScrollBar.vertical: AppScrollBar {}
                    property int dragFrom: -1

                    function syncCurrentToActive() {
                        var names = App.profiles.names || []
                        var idx = names.indexOf(App.activeProfile)
                        if (idx >= 0)
                            currentIndex = idx
                    }
                    Component.onCompleted: syncCurrentToActive()
                    Connections {
                        target: App
                        function onStateChanged() { profilesList.syncCurrentToActive() }
                    }
                    Keys.onUpPressed: {
                        if (currentIndex > 0)
                            currentIndex--
                    }
                    Keys.onDownPressed: {
                        if (currentIndex < count - 1)
                            currentIndex++
                    }
                    Keys.onReturnPressed: function(event) {
                        var names = App.profiles.names || []
                        if (currentIndex >= 0 && currentIndex < names.length)
                            App.switchProfile(names[currentIndex])
                        event.accepted = true
                    }
                    Keys.onEnterPressed: function(event) {
                        var names = App.profiles.names || []
                        if (currentIndex >= 0 && currentIndex < names.length)
                            App.switchProfile(names[currentIndex])
                        event.accepted = true
                    }
                    Keys.onSpacePressed: function(event) {
                        var names = App.profiles.names || []
                        if (currentIndex >= 0 && currentIndex < names.length)
                            App.switchProfile(names[currentIndex])
                        event.accepted = true
                    }
                    Keys.onPressed: function(event) {
                        if ((event.modifiers & Qt.ControlModifier)
                                && (event.key === Qt.Key_Up || event.key === Qt.Key_Down)) {
                            var from = currentIndex
                            var target = from + (event.key === Qt.Key_Up ? -1 : 1)
                            if (from >= 0 && target >= 0 && target < count) {
                                App.moveProfile(from, target)
                                currentIndex = target
                            }
                            event.accepted = true
                        }
                    }

                    delegate: ItemDelegate {
                        id: profileDelegate
                        width: ListView.view.width
                        height: 56
                        // Clear the overlay scrollbar thumb on the right.
                        leftPadding: 6
                        rightPadding: 12
                        hoverEnabled: true
                        activeFocusOnTab: true
                        onClicked: App.switchProfile(model.name)
                        Accessible.role: Accessible.ListItem
                        Accessible.name: model.name + (model.active ? qsTr(", active profile") : "")
                        Accessible.description: (model.langText || "") + ", " + (model.regionText || "")
                                               + (model.dirty ? qsTr(", unsaved changes") : "")
                        Accessible.checkable: true
                        Accessible.checked: !!model.active
                        Accessible.focusable: true
                        Keys.onReturnPressed: function(event) {
                            App.switchProfile(model.name)
                            event.accepted = true
                        }
                        Keys.onEnterPressed: function(event) {
                            App.switchProfile(model.name)
                            event.accepted = true
                        }

                        background: Rectangle {
                            radius: Colors.metrics.radiusSm
                            color: model.active ? Colors.colors.accentFaint
                                : (profileDelegate.hovered || (ListView.view && ListView.view.currentIndex === index)
                                   ? Colors.colors.cardHover : "transparent")
                            border.width: (profileDelegate.activeFocus
                                          || (ListView.view && ListView.view.activeFocus
                                              && ListView.view.currentIndex === index)) ? 2 : 0
                            border.color: Colors.colors.accent
                            Behavior on color {
                                ColorAnimation {
                                    duration: Colors.motionDuration(120)
                                    easing.type: Easing.OutCubic
                                }
                            }

                            Rectangle {
                                visible: model.active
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
                        contentItem: RowLayout {
                            spacing: 6
                            // Drag handle: press-drag-release to reorder.
                            // Single move on release keeps the C++ model in sync
                            // without destroying the delegate mid-drag.
                            Item {
                                Layout.preferredWidth: 20
                                Layout.fillHeight: true
                                IconImage {
                                    name: "grip-vertical"
                                    size: 14
                                    color: Colors.colors.textMuted
                                    anchors.centerIn: parent
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: held ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                                    preventStealing: true
                                    Accessible.role: Accessible.Grip
                                    Accessible.name: qsTr("Drag to reorder ") + model.name
                                    Accessible.description: qsTr("Use Ctrl+Up or Ctrl+Down in the profile list for keyboard reordering")
                                    ToolTip.visible: containsMouse && !held
                                    ToolTip.text: qsTr("Drag to reorder")
                                    ToolTip.delay: 500
                                    property bool held: false
                                    property bool moved: false
                                    property real startY: 0
                                    onPressed: function(mouse) {
                                        held = true
                                        moved = false
                                        startY = mouse.y
                                        profilesList.interactive = false
                                        profilesList.dragFrom = index
                                        mouse.accepted = true
                                    }
                                    onPositionChanged: function(mouse) {
                                        if (!held) return
                                        if (Math.abs(mouse.y - startY) > 6)
                                            moved = true
                                    }
                                    onReleased: function(mouse) {
                                        var wasMoved = moved
                                        held = false
                                        moved = false
                                        profilesList.interactive = true
                                        var from = profilesList.dragFrom
                                        profilesList.dragFrom = -1
                                        if (!wasMoved || from < 0)
                                            return
                                        var p = mapToItem(profilesList, mouse.x, mouse.y)
                                        var cx = Math.max(1, Math.min(profilesList.width - 1, profilesList.width / 2))
                                        var target = profilesList.indexAt(cx, p.y + profilesList.contentY)
                                        if (target < 0) {
                                            var est = Math.floor((p.y + profilesList.contentY) / 56)
                                            target = Math.max(0, Math.min(profilesList.count - 1, est))
                                        }
                                        if (target >= 0 && target !== from)
                                            App.moveProfile(from, target)
                                    }
                                    onCanceled: {
                                        held = false
                                        moved = false
                                        profilesList.interactive = true
                                        profilesList.dragFrom = -1
                                    }
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 2
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    Text {
                                        text: model.name
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontBody
                                        font.weight: Font.Medium
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                    }
                                    Badge {
                                        visible: !model.valid
                                        text: qsTr("No region")
                                        tone: "warning"
                                    }
                                    Badge {
                                        objectName: "profileDirtyBadge"
                                        visible: !!model.dirty
                                        text: qsTr("Unsaved")
                                        tone: "warning"
                                    }
                                    StatusDot { state: model.active ? "active" : "idle" }
                                }
                                Text {
                                    text: model.langText + " · " + model.regionText
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                }
                            }
                        }
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                spacing: Colors.metrics.spacing12

                // 4 focused sub-tabs for the active profile
                RowLayout {
                    Layout.fillWidth: true
                    Layout.rightMargin: Colors.metrics.spacing16
                    spacing: 4

                    Repeater {
                        id: profileSubTabs
                        model: ["Capture & Region", "Overlay", "OCR & Glossary", "Game & Hooks"]
                        AbstractButton {
                            id: subTab
                            objectName: "profileSubTab" + index
                            required property int index
                            required property string modelData
                            readonly property bool selected: page.activeTab === index
                            implicitWidth: subTabLabel.implicitWidth + 20
                            implicitHeight: 30
                            hoverEnabled: true
                            activeFocusOnTab: true
                            Accessible.role: Accessible.PageTab
                            Accessible.name: modelData
                            Accessible.description: selected ? qsTr("Current profile tab") : qsTr("Show ") + modelData
                            Accessible.checkable: true
                            Accessible.checked: selected
                            Accessible.focusable: true
                            onClicked: {
                                page.activeTab = index
                                if (detailScroll.contentItem)
                                    detailScroll.contentItem.contentY = 0
                            }
                            function activate() {
                                subTab.clicked()
                            }
                            Keys.onReturnPressed: function(event) {
                                subTab.activate()
                                event.accepted = true
                            }
                            Keys.onEnterPressed: function(event) {
                                subTab.activate()
                                event.accepted = true
                            }
                            Keys.onLeftPressed: function(event) {
                                page.focusSubTab(index - 1)
                                event.accepted = true
                            }
                            Keys.onRightPressed: function(event) {
                                page.focusSubTab(index + 1)
                                event.accepted = true
                            }
                            background: Rectangle {
                                radius: 6
                                color: subTab.selected ? Colors.colors.surface0
                                       : (subTab.hovered ? Colors.colors.cardHover : "transparent")
                                border.width: subTab.visualFocus ? 2 : 0
                                border.color: Colors.colors.accent
                            }
                            contentItem: Text {
                                id: subTabLabel
                                text: subTab.modelData
                                color: subTab.selected ? Colors.colors.textPrimary : Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                font.weight: subTab.selected ? Font.DemiBold : Font.Medium
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                renderType: Text.NativeRendering
                            }
                        }
                    }
                    Item { Layout.fillWidth: true }
                }

                AppScrollView {
                    id: detailScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 0
                    clip: true
                    rightPadding: Colors.metrics.spacing16
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: detailScroll.availableWidth
                        spacing: Colors.metrics.spacing16

                        ProfileBasicsCard {
                            visible: page.activeTab === 0
                            onDeleteRequested: deleteDialog.open()
                        }
                        ProfileOverlayCard {
                            visible: page.activeTab === 1
                        }
                        ProfileLearningCard {
                            visible: page.activeTab === 2
                        }
                        ProfileHookCard {
                            visible: page.activeTab === 3
                        }
                    Card {
                        Layout.fillWidth: true
                        visible: page.activeTab === 0
                        title: qsTr("Region preview")
                        subtitle: qsTr("Last captured frame · capture again after changing the region")
                        CapturePreview {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 170
                            sourceWidth: App.captureWidth
                            sourceHeight: App.captureHeight
                            boxes: App.ocrBoxes
                            showBoxes: App.settings.values.show_ocr_boxes
                            revision: App.lastCaptureRevision
                            placeholder: qsTr("No capture yet")
                        }
                    }
                }
            }

                // Sticky bottom unsaved changes bar (persists across profile tabs)
                Rectangle {
                    objectName: "profileUnsavedBar"
                    Layout.fillWidth: true
                    Layout.rightMargin: Colors.metrics.spacing16
                    visible: App.profileEditor.dirty
                    implicitHeight: 46
                    radius: Colors.metrics.radiusMd
                    color: Colors.colors.mantle
                    border.width: 1
                    border.color: Colors.colors.border

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 14
                        anchors.rightMargin: 10
                        spacing: 10

                        StatusDot { state: "warn" }
                        Badge {
                            objectName: "profileUnsavedBadge"
                            text: qsTr("Unsaved")
                            tone: "warning"
                        }
                        Text {
                            objectName: "profileUnsavedLabel"
                            Layout.fillWidth: true
                            text: qsTr("Unsaved changes to ") + App.activeProfile
                                  + qsTr(" — Discard to revert, Save profile to apply")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }
                        AppButton {
                            objectName: "profileResetButton"
                            text: qsTr("Reset overrides")
                            variant: "ghost"
                            compact: true
                            onClicked: App.resetProfileOverrides()
                        }
                        AppButton {
                            objectName: "profileDiscardButton"
                            text: qsTr("Discard")
                            variant: "ghost"
                            compact: true
                            onClicked: App.discardProfile()
                        }
                        AppButton {
                            objectName: "profileSaveButton"
                            text: qsTr("Save profile")
                            iconName: "check"
                            variant: "primary"
                            compact: true
                            onClicked: App.saveProfile()
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: newDialog
        title: qsTr("New profile")
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(380, page.width - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        readonly property string trimmedName: newName.text.trim()
        readonly property bool isDuplicate: (App.profiles.names || []).indexOf(trimmedName) >= 0
        readonly property bool canCreate: trimmedName.length > 0 && !isDuplicate
        onOpened: {
            newName.clear()
            newName.forceActiveFocus()
            standardButton(Dialog.Ok).enabled = false
        }
        contentItem: ColumnLayout {
            spacing: 6
            AppTextField {
                id: newName
                Layout.fillWidth: true
                placeholderText: qsTr("Profile name")
                Accessible.name: qsTr("Profile name")
                Accessible.description: qsTr("Enter a unique name for the new profile")
                onTextChanged: {
                    if (newDialog.visible)
                        newDialog.standardButton(Dialog.Ok).enabled = newDialog.canCreate
                }
                onAccepted: {
                    if (newDialog.canCreate)
                        newDialog.accept()
                }
            }
            Text {
                visible: newDialog.isDuplicate
                text: qsTr("A profile named '") + newDialog.trimmedName + qsTr("' already exists.")
                color: Colors.colors.warning
                font.family: Colors.fontFamily
                font.pixelSize: Colors.metrics.fontCaption
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
        }
        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.border
            Accessible.role: Accessible.Dialog
            Accessible.name: qsTr("New profile")
            Accessible.description: qsTr("Name the new profile; Enter creates it when valid, Escape cancels")
        }
        onAccepted: App.createProfile(newName.text.trim())
    }
    Dialog {
        id: deleteDialog
        title: qsTr("Delete profile?")
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(380, page.width - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        onOpened: {
            var cancelButton = deleteDialog.standardButton(Dialog.Cancel)
            if (cancelButton)
                cancelButton.forceActiveFocus(Qt.OtherFocusReason)
        }
        contentItem: Text {
            width: deleteDialog.availableWidth
            Accessible.role: Accessible.StaticText
            Accessible.name: text
            text: qsTr("Delete '") + App.activeProfile + qsTr("'? This cannot be undone.")
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontBody
            wrapMode: Text.Wrap
        }
        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.border
            Accessible.role: Accessible.Dialog
            Accessible.name: qsTr("Delete profile?")
            Accessible.description: qsTr("Confirms deleting the active profile; Escape cancels")
        }
        onAccepted: App.deleteProfile(App.activeProfile)
    }
}
