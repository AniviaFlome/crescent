import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "Labels.js" as Labels

Card {
    id: root
    objectName: "profileHookCard"

    Layout.fillWidth: true
    title: qsTr("Game & hooks")
    subtitle: qsTr("Textractor / LunaHook for Proton and native Linux games. Use only with offline single-player games.")

                        Connections {
                            target: App
                            function onActiveProfileChanged() {
                                gameExeField.text = App.gameExe
                                gameNotesField.syncText(App.gameNotes, true)
                                hookCodesField.syncText(App.hookCodesText, true)
                            }
                            function onStateChanged() {
                                if (!gameExeField.activeFocus && gameExeField.text !== App.gameExe)
                                    gameExeField.text = App.gameExe
                                gameNotesField.syncText(App.gameNotes, false)
                                hookCodesField.syncText(App.hookCodesText, false)
                            }
                        }

                        SettingRow {
                            resetKey: "input_mode"
                            resetTarget: "profile"
                            label: qsTr("Input mode")
                            description: qsTr("OCR reads the screen region; Text Hook reads dialogue directly from game memory")
                            AppComboBox {
                                id: profileInputModeCombo
                                Layout.preferredWidth: 200
                                Accessible.name: qsTr("Input mode")
                                model: ["ocr", "hook", "clipboard"]
                                displayFor: function(name) { return Labels.option(name) }
                                function syncIndex() {
                                    currentIndex = Math.max(0, model.indexOf(App.profileEditor.effectiveValues.input_mode || "ocr"))
                                }
                                Component.onCompleted: syncIndex()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileInputModeCombo.syncIndex() }
                                }
                                onActivated: App.profileEditor.setValue("input_mode", model[currentIndex])
                            }
                        }
                        SettingRow {
                            resetKey: "hook_backend"
                            resetTarget: "profile"
                            label: qsTr("Hook backend")
                            description: qsTr("Auto picks LunaHook/Textractor for Proton and CDP/Frida for native games")
                            AppComboBox {
                                id: profileHookBackendCombo
                                Layout.preferredWidth: 200
                                Accessible.name: qsTr("Hook backend")
                                model: ["auto", "lunahook", "textractor", "frida", "ldpreload", "cdp", "websocket", "procmem"]
                                displayFor: function(name) { return Labels.option(name) }
                                function syncIndex() {
                                    currentIndex = Math.max(0, model.indexOf(App.profileEditor.effectiveValues.hook_backend || "auto"))
                                }
                                Component.onCompleted: syncIndex()
                                Connections {
                                    target: App.profileEditor
                                    function onValuesChanged() { profileHookBackendCombo.syncIndex() }
                                }
                                onActivated: App.profileEditor.setValue("hook_backend", model[currentIndex])
                            }
                        }
                        NumericOverride {
                            label: qsTr("Text flush delay")
                            fieldKey: "hook_flush_ms"
                            minimum: 0
                            maximum: 2000
                            increment: 20
                            unit: "ms · coalesces character-by-character hooks"
                        }
                        SettingRow {
                            resetKey: "wine_prefix"
                            resetTarget: "profile"
                            label: qsTr("Proton prefix")
                            description: qsTr("Auto-detected from running Proton process")
                            ProfileSettingField {
                                Layout.preferredWidth: 220
                                fieldKey: "wine_prefix"
                                trimmed: true
                                placeholderText: qsTr("Auto-detect")
                            }
                        }
                        SettingRow {
                            label: qsTr("Game exe / PID")
                            AppTextField {
                                id: gameExeField
                                Layout.preferredWidth: 220
                                placeholderText: qsTr("game.exe, binary name, or PID")
                                Component.onCompleted: text = App.gameExe
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            AppButton {
                                text: qsTr("Save game info")
                                variant: "secondary"
                                onClicked: App.saveGameInfo(gameExeField.text, gameNotesField.text, hookCodesField.text)
                            }
                            AppButton {
                                id: processesButton
                                text: qsTr("Processes")
                                variant: "ghost"
                                onClicked: {
                                    App.refreshHookProcesses()
                                    processPickerPopup.open()
                                }
                            }
                            AppButton {
                                text: qsTr("Attach")
                                variant: "primary"
                                enabled: gameExeField.text.trim().length > 0
                                onClicked: App.hookAttach(gameExeField.text)
                            }
                            AppButton {
                                text: qsTr("Listen (LD_PRELOAD)")
                                variant: "ghost"
                                onClicked: App.hookListenPreload()
                            }
                            AppButton {
                                text: qsTr("Detach")
                                variant: "ghost"
                                enabled: App.hookAttached
                                onClicked: App.hookDetach()
                            }
                        }
                        Popup {
                            id: processPickerPopup
                            parent: processesButton
                            x: 0
                            y: processesButton.height + 6
                            width: 400
                            padding: 8
                            modal: false
                            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

                            background: Rectangle {
                                color: Colors.colors.mantle
                                radius: Colors.metrics.radiusMd
                                border.width: 1
                                border.color: Colors.colors.border
                            }

                            contentItem: ColumnLayout {
                                spacing: 6
                                Text {
                                    text: App.hookProcesses.length > 0
                                          ? (qsTr("Running processes (") + App.hookProcesses.length + qsTr(") — click to fill Game exe"))
                                          : qsTr("No running processes found")
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    Layout.fillWidth: true
                                    wrapMode: Text.Wrap
                                }
                                ListView {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: Math.min(240, contentHeight)
                                    visible: App.hookProcesses.length > 0
                                    clip: true
                                    model: App.hookProcesses
                                    ScrollBar.vertical: AppScrollBar {}
                                    delegate: ItemDelegate {
                                        width: ListView.view ? ListView.view.width : 0
                                        height: 32
                                        topPadding: 0
                                        bottomPadding: 0
                                        leftPadding: 8
                                        rightPadding: 8
                                        hoverEnabled: true
                                        contentItem: RowLayout {
                                            spacing: 8
                                            Text {
                                                text: String(modelData.pid || "")
                                                color: Colors.colors.textMuted
                                                font.family: Colors.monoFamily
                                                font.pixelSize: Colors.metrics.fontMicro
                                                Layout.preferredWidth: 52
                                            }
                                            Text {
                                                text: String(modelData.name || modelData)
                                                color: Colors.colors.textPrimary
                                                font.family: Colors.fontFamily
                                                font.pixelSize: Colors.metrics.fontSmall
                                                elide: Text.ElideRight
                                                Layout.fillWidth: true
                                            }
                                            Badge {
                                                visible: !!(modelData.badge)
                                                text: String(modelData.badge || "")
                                                tone: (String(modelData.kind || "native") !== "native") ? "accent" : "muted"
                                            }
                                        }
                                        background: Rectangle {
                                            radius: 4
                                            color: parent.hovered ? Colors.colors.cardHover : "transparent"
                                        }
                                        onClicked: {
                                            var val = modelData.pid ? String(modelData.pid) : String(modelData.name || modelData)
                                            gameExeField.text = val
                                            processPickerPopup.close()
                                        }
                                    }
                                }
                            }
                        }
                        Text {
                            text: qsTr("Hook: ") + (App.hookStatusText === "detached" ? qsTr("Detached") : App.hookStatusText)
                                  + (App.hookBackendActive ? " · " + App.hookBackendActive : "")
                                  + (App.hookThreadCount > 0 ? " · " + App.hookThreadCount + qsTr(" threads") : "")
                            color: Colors.colors.textMuted
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }

                        // Live Textractor-style hook thread selector
                        ColumnLayout {
                            Layout.fillWidth: true
                            visible: App.hookAttached || App.hookThreadCount > 0
                            spacing: 6

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    text: qsTr("Hook threads (") + App.hookThreads.count + ")"
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    font.weight: Font.DemiBold
                                    Layout.fillWidth: true
                                }
                                AppTextField {
                                    Layout.preferredWidth: 160
                                    implicitHeight: 28
                                    placeholderText: qsTr("Filter threads…")
                                    onTextChanged: App.hookThreads.setFilterText(text)
                                }
                                AppButton {
                                    text: qsTr("Save selection")
                                    variant: "secondary"
                                    compact: true
                                    enabled: App.hookThreadCount > 0
                                    onClicked: App.saveSelectedHookThreads()
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: Math.min(220, Math.max(52, hookThreadsList.contentHeight + 8))
                                color: Colors.colors.inputBg
                                radius: Colors.metrics.radiusSm
                                border.width: 1
                                border.color: Colors.colors.border

                                Text {
                                    anchors.centerIn: parent
                                    visible: App.hookThreads.count === 0
                                    text: qsTr("Waiting for dialogue text from game…")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                                ListView {
                                    id: hookThreadsList
                                    anchors.fill: parent
                                    anchors.margins: 4
                                    clip: true
                                    model: App.hookThreads
                                    ScrollBar.vertical: AppScrollBar {}
                                    delegate: ItemDelegate {
                                        width: ListView.view ? ListView.view.width : 0
                                        height: 44
                                        leftPadding: 8
                                        rightPadding: 8
                                        hoverEnabled: true
                                        onClicked: App.selectHookThread(model.threadId, false)
                                        background: Rectangle {
                                            radius: 4
                                            color: model.selected ? Colors.colors.accentFaint
                                                 : (parent.hovered ? Colors.colors.cardHover : "transparent")
                                            border.width: model.selected ? 1 : 0
                                            border.color: Colors.colors.accent
                                        }
                                        contentItem: ColumnLayout {
                                            spacing: 2
                                            RowLayout {
                                                Layout.fillWidth: true
                                                spacing: 6
                                                AbstractButton {
                                                    implicitWidth: 18
                                                    implicitHeight: 18
                                                    onClicked: App.selectHookThread(model.threadId, true)
                                                    ToolTip.visible: hovered
                                                    ToolTip.text: qsTr("Toggle multi-thread selection")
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
                                                    text: model.name
                                                    color: model.selected ? Colors.colors.accent : Colors.colors.textPrimary
                                                    font.family: Colors.monoFamily
                                                    font.pixelSize: Colors.metrics.fontMicro
                                                    font.weight: model.selected ? Font.Bold : Font.Medium
                                                    elide: Text.ElideRight
                                                    Layout.fillWidth: true
                                                }
                                                Text {
                                                    text: model.hookCode || model.address
                                                    color: Colors.colors.textMuted
                                                    font.family: Colors.monoFamily
                                                    font.pixelSize: Colors.metrics.fontMicro
                                                    elide: Text.ElideMiddle
                                                    Layout.maximumWidth: 160
                                                }
                                                Text {
                                                    text: "×" + model.count
                                                    color: Colors.colors.textMuted
                                                    font.family: Colors.monoFamily
                                                    font.pixelSize: Colors.metrics.fontMicro
                                                }
                                            }
                                            Text {
                                                text: model.preview || qsTr("(no text yet)")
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

                        // Live H/R/E code insertion + memory text search
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            AppTextField {
                                id: quickHookCodeField
                                Layout.fillWidth: true
                                placeholderText: qsTr("Add H/R/E code live (e.g. HS4@401000 or HV@libpango-1.0.so!pango_layout_set_text)")
                                font.family: Colors.monoFamily
                                onAccepted: {
                                    if (text.trim().length > 0) {
                                        App.addHookCode(text)
                                        text = ""
                                    }
                                }
                            }
                            AppButton {
                                text: qsTr("Add code")
                                variant: "secondary"
                                enabled: quickHookCodeField.text.trim().length > 0
                                onClicked: {
                                    App.addHookCode(quickHookCodeField.text)
                                    quickHookCodeField.text = ""
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: App.hookAttached
                            spacing: 8
                            AppTextField {
                                id: hookSearchField
                                Layout.fillWidth: true
                                placeholderText: qsTr("Search text visible on screen to find hooks…")
                                onAccepted: App.searchHookText(text)
                            }
                            AppButton {
                                text: qsTr("Find hooks")
                                variant: "ghost"
                                enabled: hookSearchField.text.trim().length > 0
                                onClicked: App.searchHookText(hookSearchField.text)
                            }
                        }
                        Repeater {
                            model: App.hookSearchResults
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    text: String(modelData.hook_code || modelData.addr || "")
                                    color: Colors.colors.accent
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                }
                                Text {
                                    text: String(modelData.preview || "")
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                                AppButton {
                                    text: qsTr("Use")
                                    variant: "ghost"
                                    compact: true
                                    onClicked: App.addHookCode(String(modelData.hook_code || ""))
                                }
                            }
                        }

                        Text {
                            text: qsTr("Saved hook codes · one H/R/E code per line")
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        AppTextArea {
                            id: hookCodesField
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(64, contentHeight + topPadding + bottomPadding)
                            placeholderText: qsTr("HS4@401000")
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            Component.onCompleted: syncText(App.hookCodesText, true)
                        }
                        Text {
                            text: qsTr("Notes")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBody
                        }
                        AppTextArea {
                            id: gameNotesField
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.max(64, contentHeight + topPadding + bottomPadding)
                            placeholderText: qsTr("Memo for this profile")
                            Component.onCompleted: syncText(App.gameNotes, true)
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 1
                            color: Colors.colors.divider
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                text: qsTr("Hook engine setup")
                                color: Colors.colors.textPrimary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontBody
                                font.weight: Font.DemiBold
                                Layout.fillWidth: true
                            }
                            AppButton {
                                objectName: "hookSetupRefreshButton"
                                text: qsTr("Revalidate")
                                variant: "ghost"
                                compact: true
                                onClicked: App.refreshHookSetup()
                            }
                            AppButton {
                                objectName: "hookSetupInstallBridgeButton"
                                text: qsTr("Install bundled bridge")
                                variant: "secondary"
                                compact: true
                                visible: !!(App.hookSetupReport.bundled_bridge
                                           && (App.hookSetupReport.bundled_bridge.bridge32
                                               || App.hookSetupReport.bundled_bridge.bridge64))
                                onClicked: App.installBundledHookBridge()
                            }
                        }
                        Text {
                            text: App.hookSetupReport.summary || qsTr("Checking hook engines…")
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Banner {
                            objectName: "hookSetupFlatpakBanner"
                            visible: !!App.hookSetupReport.flatpak
                            tone: "warning"
                            text: App.hookSetupReport.flatpak
                                  ? ((App.hookSetupReport.flatpak_guidance
                                      && App.hookSetupReport.flatpak_guidance.summary)
                                     ? App.hookSetupReport.flatpak_guidance.summary
                                     : qsTr("Flatpak sandbox limitation"))
                                  : ""
                        }
                        Text {
                            objectName: "hookSetupSandboxCapability"
                            visible: !!(App.hookSetupReport.flatpak
                                        && App.hookSetupReport.sandbox_capabilities)
                            text: (App.hookSetupReport.sandbox_capabilities
                                   && App.hookSetupReport.sandbox_capabilities.summary)
                                  ? App.hookSetupReport.sandbox_capabilities.summary : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupFlatpakGuidance"
                            visible: !!App.hookSetupReport.flatpak
                            text: App.hookSetupReport.flatpak_guidance_text || ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupLunaMissing"
                            visible: !!(App.hookSetupReport.lunahook
                                        && App.hookSetupReport.lunahook.missing
                                        && App.hookSetupReport.lunahook.missing.length > 0)
                            text: App.hookSetupReport.lunahook
                                  ? (qsTr("LunaHook missing:\n") + (App.hookSetupReport.lunahook.missing_text || ""))
                                  : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupLunaIssues"
                            visible: !!(App.hookSetupReport.lunahook
                                        && App.hookSetupReport.lunahook.issues_text
                                        && App.hookSetupReport.lunahook.issues_text.length > 0)
                            text: App.hookSetupReport.lunahook
                                  ? (App.hookSetupReport.lunahook.issues_text || "")
                                  : ""
                            color: Colors.colors.warning
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupLunaGuidance"
                            visible: !!(App.hookSetupReport.lunahook
                                        && !App.hookSetupReport.lunahook.ok
                                        && App.hookSetupReport.lunahook.guidance_text
                                        && App.hookSetupReport.lunahook.guidance_text.length > 0)
                            text: App.hookSetupReport.lunahook
                                  ? (App.hookSetupReport.lunahook.guidance_text || "")
                                  : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupTextractorMissing"
                            visible: !!(App.hookSetupReport.textractor
                                        && App.hookSetupReport.textractor.missing
                                        && App.hookSetupReport.textractor.missing.length > 0)
                            text: App.hookSetupReport.textractor
                                  ? (qsTr("TextractorCLI missing:\n") + (App.hookSetupReport.textractor.missing_text || ""))
                                  : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupTextractorIssues"
                            visible: !!(App.hookSetupReport.textractor
                                        && App.hookSetupReport.textractor.issues_text
                                        && App.hookSetupReport.textractor.issues_text.length > 0)
                            text: App.hookSetupReport.textractor
                                  ? (App.hookSetupReport.textractor.issues_text || "")
                                  : ""
                            color: Colors.colors.warning
                            font.family: Colors.monoFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        Text {
                            objectName: "hookSetupTextractorGuidance"
                            visible: !!(App.hookSetupReport.textractor
                                        && !App.hookSetupReport.textractor.ok
                                        && App.hookSetupReport.textractor.guidance_text
                                        && App.hookSetupReport.textractor.guidance_text.length > 0)
                            text: App.hookSetupReport.textractor
                                  ? (App.hookSetupReport.textractor.guidance_text || "")
                                  : ""
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                            Layout.fillWidth: true
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    text: qsTr("Auto-switch profile for running games")
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    wrapMode: Text.Wrap
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: qsTr("Watch processes and switch to a profile whose Game exe matches (skips while this profile has unsaved edits).")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    wrapMode: Text.Wrap
                                    Layout.fillWidth: true
                                }
                            }
                            AppSwitch {
                                id: profileAutoSwitchToggle
                                objectName: "profileAutoSwitchToggle"
                                Accessible.name: qsTr("Auto-switch profile for running games")
                                function sync() {
                                    if (checked !== App.profileAutoSwitch)
                                        checked = App.profileAutoSwitch
                                }
                                Component.onCompleted: sync()
                                onToggled: {
                                    if (checked !== App.profileAutoSwitch)
                                        App.setProfileAutoSwitch(checked)
                                }
                                Connections {
                                    target: App
                                    function onStateChanged() {
                                        profileAutoSwitchToggle.sync()
                                    }
                                }
                            }
                        }
}
