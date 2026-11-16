import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page

    property var languages: [
        "Inherit global", "Auto", "Japanese", "English", "Chinese (Simplified)",
        "Chinese (Traditional)", "Korean", "French", "German", "Spanish",
        "Portuguese", "Russian"
    ]
    property var anchorsList: ["above", "below", "top", "bottom", "manual"]

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Colors.metrics.spacing24
        spacing: Colors.metrics.spacing16

        PageHeader {
            title: "Profiles"
            subtitle: "Per-game region, languages and timing. Everything else is global."

            AppButton {
                text: "New profile"
                iconName: "plus"
                variant: "primary"
                onClicked: newDialog.open()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Colors.metrics.spacing16

            Rectangle {
                Layout.preferredWidth: 280
                Layout.fillHeight: true
                color: Colors.colors.mantle
                radius: Colors.metrics.radiusMd
                border.width: 1
                border.color: Colors.colors.border

                ListView {
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    spacing: 2
                    model: App.profiles

                    delegate: ItemDelegate {
                        id: profileDelegate
                        width: ListView.view.width
                        height: 58
                        hoverEnabled: true
                        onClicked: App.switchProfile(model.name)

                        background: Rectangle {
                            radius: Colors.metrics.radiusSm
                            color: model.active
                                   ? Colors.colors.accentFaint
                                   : (profileDelegate.hovered ? Colors.colors.cardHover : "transparent")
                        }

                        contentItem: ColumnLayout {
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
                                }
                                StatusDot { state: model.active ? "active" : "idle" }
                            }
                            Text {
                                text: model.regionText + " · " + model.langText
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                    }
                }
            }

            ScrollView {
                id: detailScroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                ScrollBar.vertical: AppScrollBar {}

                ColumnLayout {
                    width: detailScroll.width - 16
                    spacing: Colors.metrics.spacing16

                    Card {
                        Layout.fillWidth: true
                        title: "Profile"
                        subtitle: App.activeProfile

                        SettingRow {
                            label: "Name"
                            description: "Renames the profile file"
                            AppTextField {
                                Layout.preferredWidth: 220
                                text: App.profileEditor.values.name
                                onEditingFinished: App.renameProfile(App.activeProfile, text)
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4

                            Text {
                                text: "Region"
                                color: Colors.colors.textPrimary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontBody
                                font.weight: Font.Medium
                            }
                            Text {
                                text: App.regionText
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                            }

                            GridLayout {
                                Layout.fillWidth: true
                                columns: 4
                                columnSpacing: 6
                                rowSpacing: 4

                                Text {
                                    text: "X"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                                Text {
                                    text: "Y"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                                Text {
                                    text: "W"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                                Text {
                                    text: "H"
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                                AppSpinBox {
                                    Layout.fillWidth: true
                                    from: 0; to: 16384
                                    value: App.profileEditor.values.region_x
                                    onValueModified: App.profileEditor.setValue("region_x", value)
                                }
                                AppSpinBox {
                                    Layout.fillWidth: true
                                    from: 0; to: 16384
                                    value: App.profileEditor.values.region_y
                                    onValueModified: App.profileEditor.setValue("region_y", value)
                                }
                                AppSpinBox {
                                    Layout.fillWidth: true
                                    from: 1; to: 16384
                                    value: App.profileEditor.values.region_w
                                    onValueModified: App.profileEditor.setValue("region_w", value)
                                }
                                AppSpinBox {
                                    Layout.fillWidth: true
                                    from: 1; to: 16384
                                    value: App.profileEditor.values.region_h
                                    onValueModified: App.profileEditor.setValue("region_h", value)
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                AppButton {
                                    text: "Pick region"
                                    iconName: "crop"
                                    onClicked: App.pickRegion()
                                }
                                AppButton {
                                    text: "Auto-detect"
                                    iconName: "crosshair"
                                    onClicked: App.autoDetectRegion()
                                }
                                Item { Layout.fillWidth: true }
                            }
                        }

                        SettingRow {
                            label: "Source language"
                            description: "Auto guesses from the text; empty inherits global"
                            AppComboBox {
                                Layout.preferredWidth: 200
                                model: page.languages
                                currentIndex: {
                                    var v = App.profileEditor.values.src_lang
                                    if (v === "auto") return 1
                                    var i = model.indexOf(v || "Inherit global")
                                    return Math.max(0, i)
                                }
                                onActivated: App.profileEditor.setValue(
                                    "src_lang", currentIndex === 0 ? "" : (currentIndex === 1 ? "auto" : model[currentIndex]))
                            }
                        }

                        SettingRow {
                            label: "Target language"
                            description: "Empty means use the global setting"
                            AppComboBox {
                                Layout.preferredWidth: 200
                                model: page.languages.filter(function(l) { return l !== "Auto" })
                                currentIndex: Math.max(0, model.indexOf(
                                    App.profileEditor.values.dst_lang || "Inherit global"))
                                onActivated: App.profileEditor.setValue(
                                    "dst_lang", currentIndex === 0 ? "" : model[currentIndex])
                            }
                        }

                        SettingRow {
                            label: "Poll interval"
                            description: "0 means use the global interval"
                            AppSpinBox {
                                from: 0; to: 5000; stepSize: 100
                                value: App.profileEditor.values.interval_ms
                                onValueModified: App.profileEditor.setValue("interval_ms", value)
                            }
                        }

                        SettingRow {
                            label: "Overlay anchor"
                            description: "Where the subtitle sits relative to the region"
                            AppComboBox {
                                Layout.preferredWidth: 160
                                model: page.anchorsList
                                currentIndex: Math.max(0, model.indexOf(
                                    App.profileEditor.values.overlay_anchor || "above"))
                                onActivated: App.profileEditor.setValue(
                                    "overlay_anchor", model[currentIndex])
                            }
                        }

                        SettingRow {
                            label: "Overlay offset"
                            description: "Fine-tune the subtitle position"
                            RowLayout {
                                spacing: 6
                                AppSpinBox {
                                    from: -2000; to: 2000
                                    value: App.profileEditor.values.overlay_offset_x
                                    onValueModified: App.profileEditor.setValue("overlay_offset_x", value)
                                }
                                AppSpinBox {
                                    from: -2000; to: 2000
                                    value: App.profileEditor.values.overlay_offset_y
                                    onValueModified: App.profileEditor.setValue("overlay_offset_y", value)
                                }
                            }
                        }

                        Flow {
                            Layout.fillWidth: true
                            Layout.preferredHeight: implicitHeight
                            spacing: 8

                            AppButton {
                                text: "Save"
                                variant: "primary"
                                iconName: "check"
                                onClicked: App.saveProfile()
                            }
                            AppButton {
                                text: "Duplicate"
                                iconName: "copy"
                                variant: "ghost"
                                onClicked: App.duplicateProfile(App.activeProfile)
                            }
                            AppButton {
                                text: "Delete"
                                iconName: "trash-2"
                                variant: "danger"
                                onClicked: deleteDialog.open()
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: "Game & hooks"
                        subtitle: "Per-game exe, notes and Frida hook codes (native + Wine/Proton)"

                        SettingRow {
                            label: "Game exe"
                            AppTextField {
                                id: gameExeField
                                Layout.preferredWidth: 260
                                text: App.gameExe
                                placeholderText: "/path/to/game.exe or name"
                            }
                        }
                        SettingRow {
                            label: "Notes"
                            AppTextField {
                                id: gameNotesField
                                Layout.preferredWidth: 260
                                text: App.gameNotes
                                placeholderText: "Memo for this profile"
                            }
                        }
                        SettingRow {
                            label: "Hook codes"
                            description: "One H/R/E code per line (Textractor-style)"
                            AppTextField {
                                id: hookCodesField
                                Layout.preferredWidth: 260
                                text: App.hookCodesText
                                placeholderText: "H1234..."
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            AppButton {
                                text: "Save game info"
                                variant: "secondary"
                                onClicked: App.saveGameInfo(gameExeField.text, gameNotesField.text, hookCodesField.text)
                            }
                            AppButton {
                                text: "Processes"
                                variant: "ghost"
                                onClicked: App.refreshHookProcesses()
                            }
                            AppButton {
                                text: "Attach"
                                variant: "ghost"
                                onClicked: App.hookAttach(gameExeField.text)
                            }
                            AppButton {
                                text: "Detach"
                                variant: "ghost"
                                onClicked: App.hookDetach()
                            }
                        }
                        Text {
                            text: "Hook: " + App.hookStatusText + (App.hookProcesses.length > 0 ? (" · " + App.hookProcesses.length + " processes") : "")
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: "Region preview"
                        subtitle: "What Crescent will read"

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
        }
    }

    Dialog {
        id: newDialog
        title: "New profile"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: 380
        standardButtons: Dialog.Ok | Dialog.Cancel

        contentItem: ColumnLayout {
            spacing: 8
            AppTextField {
                id: newName
                Layout.fillWidth: true
                placeholderText: "Profile name"
            }
        }

        background: Rectangle {
            color: Colors.colors.mantle
            radius: Colors.metrics.radiusLg
            border.width: 1
            border.color: Colors.colors.border
        }

        onAccepted: App.createProfile(newName.text)
    }

    Dialog {
        id: deleteDialog
        title: "Delete profile?"
        modal: true
        anchors.centerIn: Overlay.overlay
        width: 380
        standardButtons: Dialog.Ok | Dialog.Cancel

        contentItem: Text {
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
