import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page
    property int activeTab: 0


    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: Colors.metrics.spacing16
        anchors.topMargin: Colors.metrics.spacing16
        anchors.bottomMargin: Colors.metrics.spacing16
        anchors.rightMargin: 0
        spacing: Colors.metrics.spacing16

        PageHeader {
            Layout.rightMargin: Colors.metrics.spacing16
            title: "Profiles"
            subtitle: "Capture regions and per-game overrides."

            AppButton {
                text: "New profile"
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
                    Keys.onReturnPressed: {
                        var names = App.profiles.names || []
                        if (currentIndex >= 0 && currentIndex < names.length)
                            App.switchProfile(names[currentIndex])
                    }
                    Keys.onEnterPressed: {
                        var names = App.profiles.names || []
                        if (currentIndex >= 0 && currentIndex < names.length)
                            App.switchProfile(names[currentIndex])
                    }

                    delegate: ItemDelegate {
                        id: profileDelegate
                        width: ListView.view.width
                        height: 56
                        // Clear the overlay scrollbar thumb on the right.
                        leftPadding: 6
                        rightPadding: 12
                        hoverEnabled: true
                        onClicked: App.switchProfile(model.name)
                        Accessible.name: model.name + (model.active ? ", active profile" : "")

                        background: Rectangle {
                            radius: Colors.metrics.radiusSm
                            color: model.active ? Colors.colors.accentFaint
                                : (profileDelegate.hovered || (ListView.view && ListView.view.currentIndex === index)
                                   ? Colors.colors.cardHover : "transparent")
                            border.width: profileDelegate.activeFocus ? 1 : 0
                            border.color: Colors.colors.accent
                            Behavior on color {
                                ColorAnimation { duration: 120; easing.type: Easing.OutCubic }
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
                                    ToolTip.visible: containsMouse && !held
                                    ToolTip.text: "Drag to reorder"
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
                                        text: "No region"
                                        tone: "warning"
                                    }
                                    Badge {
                                        objectName: "profileDirtyBadge"
                                        visible: !!model.dirty
                                        text: "Unsaved"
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
                            onClicked: {
                                page.activeTab = index
                                if (detailScroll.contentItem)
                                    detailScroll.contentItem.contentY = 0
                            }
                            background: Rectangle {
                                radius: 6
                                color: subTab.selected ? Colors.colors.surface0
                                       : (subTab.hovered ? Colors.colors.cardHover : "transparent")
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
                        title: "Region preview"
                        subtitle: "Last captured frame · capture again after changing the region"
                        CapturePreview {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 170
                            sourceWidth: App.captureWidth
                            sourceHeight: App.captureHeight
                            boxes: App.ocrBoxes
                            showBoxes: App.settings.values.show_ocr_boxes
                            revision: App.lastCaptureRevision
                            placeholder: "No capture yet"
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
                            text: "Unsaved"
                            tone: "warning"
                        }
                        Text {
                            objectName: "profileUnsavedLabel"
                            Layout.fillWidth: true
                            text: "Unsaved changes to " + App.activeProfile
                                  + " — Discard to revert, Save profile to apply"
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }
                        AppButton {
                            objectName: "profileResetButton"
                            text: "Reset overrides"
                            variant: "ghost"
                            compact: true
                            onClicked: App.resetProfileOverrides()
                        }
                        AppButton {
                            objectName: "profileDiscardButton"
                            text: "Discard"
                            variant: "ghost"
                            compact: true
                            onClicked: App.discardProfile()
                        }
                        AppButton {
                            objectName: "profileSaveButton"
                            text: "Save profile"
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
        title: "New profile"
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
                placeholderText: "Profile name"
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
                text: "A profile named '" + newDialog.trimmedName + "' already exists."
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
        }
        onAccepted: App.createProfile(newName.text.trim())
    }
    Dialog {
        id: deleteDialog
        title: "Delete profile?"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(380, page.width - 32)
        standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Text {
            width: deleteDialog.availableWidth
            text: "Delete '" + App.activeProfile + "'? This cannot be undone."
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
        }
        onAccepted: App.deleteProfile(App.activeProfile)
    }
}
