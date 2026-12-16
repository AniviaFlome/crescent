import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

Item {
    id: root
    objectName: "onboardingWizard"
    anchors.fill: parent
    visible: App.onboardingVisible
    z: 80
    focus: visible
    Accessible.role: Accessible.Dialog
    Accessible.name: qsTr("Set up Crescent")
    Accessible.description: qsTr("Guided setup wizard, step ")
                            + (App.onboardingStep + 1) + qsTr(" of ")
                            + App.onboardingStepCount + ": " + currentStepName
    Accessible.focusable: true

    property Item previousFocus: null

    Component.onCompleted: {
        if (visible) {
            previousFocus = Window.activeFocusItem
            Qt.callLater(function() {
                if (root.visible && onboardingCloseButton)
                    onboardingCloseButton.forceActiveFocus(Qt.TabFocusReason)
            })
        }
    }

    onVisibleChanged: {
        if (visible) {
            previousFocus = Window.activeFocusItem
            Qt.callLater(function() {
                if (root.visible && onboardingCloseButton)
                    onboardingCloseButton.forceActiveFocus(Qt.TabFocusReason)
            })
        } else {
            var target = previousFocus
            previousFocus = null
            if (target && target.visible)
                Qt.callLater(function() { target.forceActiveFocus(Qt.OtherFocusReason) })
        }
    }

    Keys.onEscapePressed: function(event) {
        App.skipOnboarding()
        event.accepted = true
    }

    readonly property var stepNames: [
        qsTr("Capabilities"), qsTr("Capture source"), qsTr("Languages"),
        qsTr("Test translation"), qsTr("Hotkeys")
    ]
    readonly property var allHotkeyKeys: [
        "hotkey_region", "hotkey_capture", "hotkey_pause",
        "hotkey_overlay", "hotkey_palette", "hotkey_minimize"
    ]
    readonly property var inAppBindings: [
        { key: "hotkey_capture", label: qsTr("Capture / trigger"), hint: qsTr("OCR the selected region") },
        { key: "hotkey_region", label: qsTr("Pick region"), hint: qsTr("Select the capture area") },
        { key: "hotkey_pause", label: qsTr("Pause / resume"), hint: qsTr("Start or stop automatic translation") },
        { key: "hotkey_overlay", label: qsTr("Show / hide overlay"), hint: qsTr("Toggle the subtitle plate") }
    ]
    readonly property string duplicateText: {
        var seen = {}
        var dup = []
        for (var i = 0; i < allHotkeyKeys.length; i++) {
            var v = String(App.settings.values[allHotkeyKeys[i]] || "")
                    .trim().toUpperCase()
            if (v === "") continue
            if (seen[v]) {
                if (dup.indexOf(v) < 0) dup.push(v)
            } else {
                seen[v] = true
            }
        }
        return dup.length > 0 ? qsTr("Duplicate binding: ") + dup.join(", ") : ""
    }
    readonly property string srcLangValue: String(App.profileEditor.effectiveValues.src_lang || "")
    readonly property string dstLangValue: String(App.profileEditor.effectiveValues.dst_lang || "")
    readonly property string currentStepName: {
        var idx = Math.max(0, Math.min(root.stepNames.length - 1, App.onboardingStep))
        return root.stepNames[idx]
    }

    component WizardShortcutField: HotkeyField {
        id: field
        required property string fieldKey
        property string accessibleLabel: ""

        Layout.preferredWidth: 210
        label: accessibleLabel
        sequence: App.settings.values[fieldKey] || ""
        Connections {
            target: App.settings
            function onValuesChanged() {
                var v = App.settings.values[field.fieldKey] || ""
                if (field.sequence !== v)
                    field.sequence = v
            }
        }
        onCaptured: function(sequence) {
            if ((App.settings.values[field.fieldKey] || "") !== sequence)
                App.settings.setValue(field.fieldKey, sequence)
        }
    }

    // Dismissible scrim: blocks interaction with the console behind the wizard.
    Rectangle {
        anchors.fill: parent
        color: Colors.colors.crust
        opacity: 0.78
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
        }
    }

    Rectangle {
        id: dialog
        objectName: "onboardingWizardDialog"
        anchors.centerIn: parent
        width: Math.min(parent.width - 48, 720)
        height: Math.min(parent.height - 48, 560)
        Accessible.role: Accessible.Dialog
        Accessible.name: qsTr("Setup wizard")
        radius: Colors.metrics.radiusMd
        color: Colors.colors.mantle
        border.width: 1
        border.color: Colors.colors.border

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 20
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                IconImage {
                    name: "moon"
                    size: 18
                    color: Colors.colors.accent
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1

                    Text {
                        Layout.fillWidth: true
                        text: qsTr("Set up Crescent")
                        color: Colors.colors.textPrimary
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontTitle3
                        font.weight: Font.DemiBold
                    }
                    Text {
                        objectName: "onboardingStepLabel"
                        Layout.fillWidth: true
                        text: qsTr("Step ") + (App.onboardingStep + 1) + qsTr(" of ")
                              + App.onboardingStepCount + " · " + root.currentStepName
                        color: Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                    }
                }
                IconButton {
                    id: onboardingCloseButton
                    objectName: "onboardingCloseButton"
                    iconName: "x"
                    tooltip: qsTr("Skip setup")
                    onClicked: App.skipOnboarding()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 4
                Repeater {
                    model: App.onboardingStepCount
                    delegate: Rectangle {
                        required property int index
                        Layout.fillWidth: true
                        implicitHeight: 3
                        radius: 1.5
                        color: index <= App.onboardingStep
                               ? Colors.colors.accent : Colors.colors.surface2
                    }
                }
            }

            StackLayout {
                objectName: "onboardingStepStack"
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: App.onboardingStep
                clip: true

                // Step 0: backend / capability check
                AppScrollView {
                    id: capabilityStep
                    objectName: "onboardingCapabilityStep"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: capabilityStep.availableWidth
                        spacing: 10

                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Check your capabilities")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBodyLarge
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Crescent uses the tools below on this system. Optional items can be added later from Settings and Diagnostics.")
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Badge {
                                text: App.ocrAvailable ? qsTr("OCR ready") : qsTr("OCR missing")
                                tone: App.ocrAvailable ? "success" : "warning"
                            }
                            Badge {
                                text: App.portalAvailable ? qsTr("Portal ready")
                                      : (App.wayland ? qsTr("Fallback capture") : qsTr("X11 capture"))
                                tone: App.portalAvailable || App.wayland ? "success" : "info"
                            }
                            Badge {
                                text: App.enabledProviderNames.length > 0
                                      ? (App.enabledProviderNames.length + (App.enabledProviderNames.length === 1 ? qsTr(" provider") : qsTr(" providers")))
                                      : qsTr("No provider")
                                tone: App.enabledProviderNames.length > 0 ? "success" : "warning"
                            }
                            Item { Layout.fillWidth: true }
                        }
                        Repeater {
                            model: App.onboardingCapabilities
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 8

                                IconImage {
                                    name: modelData.ok ? "check" : "x"
                                    size: 14
                                    color: modelData.ok
                                           ? Colors.colors.success : Colors.colors.danger
                                    Layout.alignment: Qt.AlignTop
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.name || ""
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontSmall
                                        font.weight: Font.Medium
                                        wrapMode: Text.Wrap
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: String(modelData.detail || "")
                                              + (modelData.tier === "optional"
                                                 ? qsTr(" · optional") : qsTr(" · required"))
                                        color: Colors.colors.textMuted
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                        wrapMode: Text.Wrap
                                    }
                                }
                            }
                        }
                        AppButton {
                            objectName: "onboardingRefreshCapabilitiesButton"
                            text: qsTr("Refresh check")
                            iconName: "refresh-cw"
                            variant: "ghost"
                            compact: true
                            onClicked: App.refreshOnboardingCapabilities()
                        }
                    }
                }

                // Step 1: capture source / region selection
                AppScrollView {
                    id: captureStep
                    objectName: "onboardingCaptureStep"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: captureStep.availableWidth
                        spacing: 10

                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Choose what to capture")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBodyLarge
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Pick the dialogue area on screen, auto-detect a text box, or pin a window/monitor with the portal.")
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: captureStatus.implicitHeight + 24
                            radius: Colors.metrics.radiusSm
                            color: Colors.colors.base
                            border.width: 1
                            border.color: Colors.colors.border

                            RowLayout {
                                id: captureStatus
                                anchors.fill: parent
                                anchors.margins: 12
                                spacing: 10

                                StatusDot {
                                    state: App.regionValid ? "ok" : "idle"
                                    Layout.alignment: Qt.AlignTop
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2

                                    Text {
                                        Layout.fillWidth: true
                                        text: App.regionValid
                                              ? App.regionText
                                              : qsTr("No region selected yet")
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.monoFamily
                                        font.pixelSize: Colors.metrics.fontSmall
                                        font.weight: Font.DemiBold
                                        wrapMode: Text.Wrap
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: App.portalPinned
                                              ? (qsTr("Pinned ") + (App.portalSourceType || qsTr("source"))
                                                 + (App.portalSourceTitle
                                                    ? (": " + App.portalSourceTitle) : ""))
                                              : (App.portalAvailable
                                                 ? qsTr("Desktop capture ready — portable screenshots or pick a region.")
                                                 : qsTr("Grim/MSS fallback capture — pick a region on screen."))
                                        color: Colors.colors.textSecondary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                        wrapMode: Text.Wrap
                                    }
                                }
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8

                            AppButton {
                                objectName: "onboardingPickRegionButton"
                                text: qsTr("Pick region")
                                iconName: "crop"
                                variant: "primary"
                                compact: true
                                onClicked: App.pickRegion()
                            }
                            AppButton {
                                objectName: "onboardingAutoDetectButton"
                                text: qsTr("Auto-detect textbox")
                                iconName: "scan"
                                variant: "secondary"
                                compact: true
                                onClicked: App.autoDetectRegion()
                            }
                            AppButton {
                                objectName: "onboardingPinWindowButton"
                                text: qsTr("Pin window…")
                                iconName: "monitor"
                                variant: "secondary"
                                compact: true
                                enabled: App.portalAvailable
                                onClicked: App.selectPortalWindow()
                            }
                            AppButton {
                                objectName: "onboardingPinMonitorButton"
                                text: qsTr("Pin monitor…")
                                variant: "secondary"
                                compact: true
                                enabled: App.portalAvailable
                                onClicked: App.selectPortalMonitor()
                            }
                            AppButton {
                                objectName: "onboardingClearSourceButton"
                                text: qsTr("Clear source")
                                variant: "ghost"
                                compact: true
                                visible: App.portalPinned
                                onClicked: App.clearPortalSource()
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: App.wayland && App.portalAvailable
                                  ? qsTr("Tip: pinning a game window makes capture follow it anywhere on Wayland. You can also continue and pick a region later.")
                                  : qsTr("You can also continue and pick a region later — the wizard remembers your progress.")
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                        }
                    }
                }

                // Step 2: source / target languages
                AppScrollView {
                    id: languageStep
                    objectName: "onboardingLanguageStep"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: languageStep.availableWidth
                        spacing: 10

                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Pick your languages")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBodyLarge
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Choose the language in your game and the language you want to read. Auto works best when the source language is unknown.")
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 12

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4

                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("Source language")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                                AppComboBox {
                                    id: srcCombo
                                    objectName: "onboardingSrcLanguageCombo"
                                    Layout.fillWidth: true
                                    Accessible.name: qsTr("Source language")
                                    model: {
                                        var list = [qsTr("Not set"), qsTr("Auto")].concat(App.languages)
                                        var v = root.srcLangValue
                                        if (v && v.toLowerCase() !== "auto"
                                                && list.indexOf(v) < 0)
                                            list.push(v)
                                        return list
                                    }
                                    function syncIndex() {
                                        var v = root.srcLangValue
                                        if (!v)
                                            currentIndex = 0
                                        else if (v.toLowerCase() === "auto")
                                            currentIndex = 1
                                        else
                                            currentIndex = Math.max(0, model.indexOf(v))
                                    }
                                    Component.onCompleted: syncIndex()
                                    onModelChanged: syncIndex()
                                    onActivated: App.setOnboardingLanguage(
                                        "src_lang",
                                        currentIndex === 0 ? ""
                                        : (currentIndex === 1 ? "auto" : model[currentIndex]))
                                    Connections {
                                        target: App.profileEditor
                                        function onValuesChanged() { srcCombo.syncIndex() }
                                    }
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4

                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("Target language")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                }
                                AppComboBox {
                                    id: dstCombo
                                    objectName: "onboardingDstLanguageCombo"
                                    Layout.fillWidth: true
                                    Accessible.name: qsTr("Target language")
                                    model: {
                                        var list = [qsTr("Not set")].concat(App.languages)
                                        var v = root.dstLangValue
                                        if (v && list.indexOf(v) < 0)
                                            list.push(v)
                                        return list
                                    }
                                    function syncIndex() {
                                        var v = root.dstLangValue
                                        currentIndex = !v ? 0 : Math.max(0, model.indexOf(v))
                                    }
                                    Component.onCompleted: syncIndex()
                                    onModelChanged: syncIndex()
                                    onActivated: App.setOnboardingLanguage(
                                        "dst_lang",
                                        currentIndex === 0 ? "" : model[currentIndex])
                                    Connections {
                                        target: App.profileEditor
                                        function onValuesChanged() { dstCombo.syncIndex() }
                                    }
                                }
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Applied to the active profile ") + App.activeProfile
                                  + qsTr(" and used by the worker immediately.")
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                        }
                    }
                }

                // Step 3: test translation
                AppScrollView {
                    id: testStep
                    objectName: "onboardingTestStep"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: testStep.availableWidth
                        spacing: 10

                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Try a test translation")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBodyLarge
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Send a short phrase through the configured provider chain. It runs in the background, so the window stays responsive.")
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8

                            AppTextField {
                                id: testInput
                                objectName: "onboardingTestInput"
                                Layout.fillWidth: true
                                text: qsTr("Hello, world!")
                                placeholderText: qsTr("Type a phrase to test")
                                Accessible.name: qsTr("Test phrase")
                                Accessible.description: qsTr("Enter a phrase and press Enter or activate Translate test")
                                Keys.onReturnPressed: function(event) {
                                    if (!App.onboardingTestRunning)
                                        App.testOnboardingTranslation(testInput.text)
                                    event.accepted = true
                                }
                                Keys.onEnterPressed: function(event) {
                                    if (!App.onboardingTestRunning)
                                        App.testOnboardingTranslation(testInput.text)
                                    event.accepted = true
                                }
                            }
                            AppButton {
                                objectName: "onboardingTestButton"
                                text: qsTr("Translate test")
                                iconName: "zap"
                                variant: "primary"
                                loading: App.onboardingTestRunning
                                enabled: !App.onboardingTestRunning
                                onClicked: App.testOnboardingTranslation(testInput.text)
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Provider chain: ")
                                  + (App.enabledProviderNames.length > 0
                                     ? App.enabledProviderNames.join(", ")
                                     : qsTr("none enabled"))
                            color: Colors.colors.textMuted
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: testResult.implicitHeight + 24
                            radius: Colors.metrics.radiusSm
                            color: Colors.colors.base
                            border.width: 1
                            border.color: App.onboardingTestError !== ""
                                          ? Colors.colors.danger : Colors.colors.border

                            ColumnLayout {
                                id: testResult
                                anchors.fill: parent
                                anchors.margins: 12
                                spacing: 4

                                Text {
                                    objectName: "onboardingTestError"
                                    visible: App.onboardingTestError !== ""
                                    Layout.fillWidth: true
                                    text: App.onboardingTestError
                                    color: Colors.colors.danger
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    wrapMode: Text.Wrap
                                }
                                Text {
                                    visible: App.onboardingTestRunning
                                    Layout.fillWidth: true
                                    text: qsTr("Translating…")
                                    color: Colors.colors.textSecondary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                }
                                Text {
                                    objectName: "onboardingTestResult"
                                    visible: App.onboardingTestDst !== ""
                                             && !App.onboardingTestRunning
                                    Layout.fillWidth: true
                                    text: App.onboardingTestDst
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontTitle3
                                    wrapMode: Text.Wrap
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    visible: App.onboardingTestDst !== ""
                                    spacing: 6

                                    Text {
                                        Layout.fillWidth: true
                                        text: App.onboardingTestSrc
                                        color: Colors.colors.textMuted
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                        elide: Text.ElideRight
                                    }
                                    Badge {
                                        text: App.onboardingTestProvider || qsTr("auto")
                                        tone: "accent"
                                    }
                                }
                                Text {
                                    visible: !App.onboardingTestRunning
                                             && App.onboardingTestDst === ""
                                             && App.onboardingTestError === ""
                                    Layout.fillWidth: true
                                    text: qsTr("The result appears here. If translation fails, check Settings → Translation or go back to change languages.")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    wrapMode: Text.Wrap
                                }
                            }
                        }
                    }
                }

                // Step 4: hotkey setup
                AppScrollView {
                    id: hotkeyStep
                    objectName: "onboardingHotkeyStep"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                    ScrollBar.vertical: AppScrollBar {}

                    ColumnLayout {
                        width: hotkeyStep.availableWidth
                        spacing: 10

                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Set up your hotkeys")
                            color: Colors.colors.textPrimary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontBodyLarge
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            text: qsTr("Rebind any in-app shortcut. Click a field and press a key combination; Escape clears it. Changes apply when you finish setup.")
                            color: Colors.colors.textSecondary
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontSmall
                            wrapMode: Text.Wrap
                        }
                        Repeater {
                            model: root.inAppBindings
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 12

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.label
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontSmall
                                        font.weight: Font.Medium
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.hint
                                        color: Colors.colors.textSecondary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                        wrapMode: Text.Wrap
                                    }
                                }
                                WizardShortcutField {
                                    fieldKey: modelData.key
                                    accessibleLabel: modelData.label
                                }
                            }
                        }
                        Text {
                            objectName: "onboardingHotkeyDuplicate"
                            visible: root.duplicateText !== ""
                            Layout.fillWidth: true
                            text: root.duplicateText
                            color: Colors.colors.warning
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            wrapMode: Text.Wrap
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: globalHotkeyRow.implicitHeight + 20
                            radius: Colors.metrics.radiusSm
                            color: Colors.colors.base
                            border.width: 1
                            border.color: Colors.colors.border

                            RowLayout {
                                id: globalHotkeyRow
                                anchors.fill: parent
                                anchors.margins: 10
                                spacing: 12

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        Layout.fillWidth: true
                                        text: qsTr("System-wide capture shortcut")
                                        color: Colors.colors.textPrimary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontSmall
                                        font.weight: Font.Medium
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: qsTr("Bind ")
                                              + (App.settings.values.hotkey_capture || qsTr("the capture shortcut"))
                                              + qsTr(" through the GlobalShortcuts portal or X11 so it works while the game has focus.")
                                        color: Colors.colors.textSecondary
                                        font.family: Colors.fontFamily
                                        font.pixelSize: Colors.metrics.fontCaption
                                        wrapMode: Text.Wrap
                                    }
                                }
                                SettingSwitch {
                                    objectName: "onboardingGlobalHotkeySwitch"
                                    configKey: "global_hotkey"
                                    Accessible.name: qsTr("System-wide capture shortcut")
                                    Accessible.description: qsTr("Bind the capture shortcut through the GlobalShortcuts portal or X11")
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Badge {
                                visible: App.globalHotkeyStatus !== ""
                                text: App.globalHotkeyStatus.indexOf("failed") >= 0
                                      || App.globalHotkeyStatus.indexOf("unavailable") >= 0
                                      ? qsTr("Shortcut error") : qsTr("Shortcuts")
                                tone: App.globalHotkeyStatus.indexOf("failed") >= 0
                                      || App.globalHotkeyStatus.indexOf("unavailable") >= 0
                                      ? "warning" : "success"
                            }
                            Text {
                                objectName: "onboardingHotkeyStatus"
                                Layout.fillWidth: true
                                visible: App.globalHotkeyStatus !== ""
                                text: App.globalHotkeyStatus
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                wrapMode: Text.Wrap
                            }
                        }
                        AppButton {
                            objectName: "onboardingApplyHotkeysButton"
                            text: qsTr("Apply shortcuts")
                            iconName: "keyboard"
                            variant: "ghost"
                            compact: true
                            onClicked: App.applyOnboardingHotkeys()
                        }
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Text {
                    Layout.fillWidth: true
                    text: qsTr("Progress is saved automatically. You can skip and reopen the wizard from Settings → Advanced.")
                    color: Colors.colors.textMuted
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    wrapMode: Text.Wrap
                }
                AppButton {
                    objectName: "onboardingBackButton"
                    text: qsTr("Back")
                    variant: "ghost"
                    visible: App.onboardingStep > 0
                    onClicked: App.onboardingBack()
                }
                AppButton {
                    objectName: "onboardingSkipButton"
                    text: qsTr("Skip setup")
                    variant: "ghost"
                    onClicked: App.onboardingSkip()
                }
                AppButton {
                    objectName: "onboardingNextButton"
                    text: qsTr("Next")
                    iconName: "chevron-right"
                    variant: "primary"
                    visible: App.onboardingStep < App.onboardingStepCount - 1
                    onClicked: App.onboardingNext()
                }
                AppButton {
                    objectName: "onboardingFinishButton"
                    text: qsTr("Finish")
                    iconName: "check"
                    variant: "primary"
                    visible: App.onboardingStep === App.onboardingStepCount - 1
                    onClicked: App.onboardingFinish()
                }
            }
        }
    }
}
