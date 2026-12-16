import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "../components"

Item {
    id: page
    Accessible.name: qsTr("Diagnostics")

    function formatBytes(value) {
        var n = Number(value || 0)
        if (n < 1024)
            return Math.round(n) + " B"
        if (n < 1024 * 1024)
            return (n / 1024).toFixed(1) + " KB"
        return (n / (1024 * 1024)).toFixed(1) + " MB"
    }

    function cacheSummary() {
        var s = App.cacheStats || ({})
        if (s.status === "disabled")
            return qsTr("Cache disabled — enable it in Settings → Translation and save")
        if (s.status === "unavailable" || s.status === "error")
            return qsTr("Cache unavailable") + (s.error ? " — " + s.error : "")
        var diskEntries = (s.disk_entries === null || s.disk_entries === undefined)
                          ? "—" : String(s.disk_entries)
        return qsTr("Memory ") + (s.memory_entries || 0) + "/" + (s.memory_limit || 0)
               + qsTr(" entries · Disk ") + diskEntries + qsTr(" entries · ")
               + page.formatBytes(s.disk_bytes || 0)
               + " · " + (s.hits || 0) + qsTr(" hits / ") + (s.misses || 0) + qsTr(" misses")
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
            title: qsTr("Diagnostics")
            subtitle: qsTr("Check capabilities and inspect complete error details.")
            AppButton {
                text: qsTr("Refresh")
                iconName: "refresh-cw"
                variant: "ghost"
                onClicked: App.refreshDiagnostics()
            }
            AppButton {
                text: qsTr("Copy report")
                iconName: "copy"
                variant: "secondary"
                onClicked: App.copyDiagnostics()
            }
            AppButton {
                text: qsTr("Export bundle…")
                iconName: "download"
                variant: "ghost"
                onClicked: App.exportDiagnostics()
            }
        }
        AppScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            rightPadding: Colors.metrics.spacing16
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical: AppScrollBar {}

            ColumnLayout {
                width: scroll.availableWidth
                spacing: Colors.metrics.spacing16

                // Active stack summary strip
                Card {
                    Layout.fillWidth: true
                    padding: 14
                    cardColor: Colors.colors.mantle

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 16
                        Repeater {
                            model: [
                                { label: qsTr("Profile"), value: App.activeProfile || "default" },
                                { label: qsTr("Session"), value: App.wayland ? "Wayland" : "X11" },
                                { label: qsTr("Capture"), value: App.captureBackend || (App.portalAvailable ? "Portal ready" : "Fallback") },
                                { label: qsTr("OCR"), value: App.ocrEngine || "RapidOCR" }
                            ]
                            ColumnLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    text: modelData.label
                                    color: Colors.colors.textMuted
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    font.weight: Font.Medium
                                }
                                Text {
                                    text: modelData.value
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    font.weight: Font.DemiBold
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }
                }

                Card {
                    objectName: "diagnosticsActiveChainCard"
                    Layout.fillWidth: true
                    title: qsTr("Active chain")
                    subtitle: qsTr("Applied provider order from the saved configuration. Secrets are never shown.")

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Badge {
                            text: App.activeChain.length + qsTr(" active")
                            tone: "accent"
                        }
                        Badge {
                            visible: App.settings.dirty
                            text: qsTr("Draft unsaved")
                            tone: "warning"
                        }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            text: qsTr("Edit chain")
                            variant: "ghost"
                            compact: true
                            onClicked: {
                                App.setCurrentPage(3)
                                App.setSettingsPage(3)
                            }
                        }
                    }

                    Text {
                        visible: App.activeChain.length === 0
                        Layout.fillWidth: true
                        text: qsTr("No active providers. Add and enable one in Settings → Translation.")
                        color: Colors.colors.warning
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontSmall
                        wrapMode: Text.Wrap
                    }

                    Repeater {
                        model: App.activeChain
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Colors.metrics.spacing12
                            Text {
                                text: modelData.position + "."
                                color: Colors.colors.textMuted
                                font.family: Colors.monoFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                Layout.preferredWidth: 22
                                Layout.alignment: Qt.AlignTop
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 2
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.name
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    font.weight: Font.Medium
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.type
                                          + (modelData.model ? " · " + modelData.model : "")
                                          + (modelData.keyCount > 0 ? " · " + modelData.keyCount + (modelData.keyCount === 1 ? qsTr(" key") : qsTr(" keys")) : "")
                                    color: Colors.colors.textMuted
                                    font.family: Colors.monoFamily
                                    font.pixelSize: Colors.metrics.fontMicro
                                    wrapMode: Text.WrapAnywhere
                                }
                            }
                        }
                    }

                    Text {
                        visible: App.settings.dirty
                        Layout.fillWidth: true
                        text: qsTr("Settings draft has unsaved changes; these are not applied to the active chain yet.")
                        color: Colors.colors.warning
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        wrapMode: Text.Wrap
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 1
                        color: Colors.colors.divider
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 2
                            RowLayout {
                                spacing: 8
                                Text {
                                    text: qsTr("Translation cache")
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    font.weight: Font.Medium
                                }
                                Badge {
                                    text: {
                                        var s = App.cacheStats || ({})
                                        if (s.status === "disabled") return qsTr("Disabled")
                                        if (s.status === "unavailable" || s.status === "error") return qsTr("Unavailable")
                                        return qsTr("Active")
                                    }
                                    tone: {
                                        var s = App.cacheStats || ({})
                                        if (s.status === "disabled") return "muted"
                                        if (s.status === "unavailable" || s.status === "error") return "warning"
                                        return "success"
                                    }
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: page.cacheSummary()
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                wrapMode: Text.Wrap
                            }
                        }
                        AppButton {
                            text: qsTr("Refresh")
                            iconName: "refresh-cw"
                            variant: "ghost"
                            compact: true
                            onClicked: App.refreshCacheStats()
                        }
                        AppButton {
                            objectName: "diagnosticsClearCacheButton"
                            text: App.cacheClearing ? qsTr("Clearing…") : qsTr("Clear cache")
                            iconName: "trash-2"
                            variant: "secondary"
                            compact: true
                            loading: App.cacheClearing
                            enabled: !App.cacheClearing
                            onClicked: App.clearTranslationCache()
                        }
                    }

                    ColumnLayout {
                        visible: App.providerDiagnostics.length > 0
                        Layout.fillWidth: true
                        spacing: 4
                        Text {
                            text: qsTr("Provider migration / fallback warnings")
                            color: Colors.colors.warning
                            font.family: Colors.fontFamily
                            font.pixelSize: Colors.metrics.fontCaption
                            font.weight: Font.DemiBold
                        }
                        Repeater {
                            model: App.providerDiagnostics
                            Text {
                                required property string modelData
                                Layout.fillWidth: true
                                text: "• " + modelData
                                textFormat: Text.PlainText
                                color: Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                wrapMode: Text.Wrap
                            }
                        }
                    }
                }

                Card {
                    Layout.fillWidth: true
                    title: qsTr("Core stack")
                    subtitle: qsTr("Capture, overlay, and primary OCR runtime.")
                    Repeater {
                        model: (App.capabilities || []).filter(function(c) { return (c.tier || "core") === "core" })
                        ColumnLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 2
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Colors.metrics.spacing12
                                StatusDot { state: modelData.ok ? "ok" : "down" }
                                Text {
                                    text: modelData.name
                                    color: Colors.colors.textPrimary
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontSmall
                                    Layout.preferredWidth: 160
                                    wrapMode: Text.Wrap
                                }
                                Text {
                                    text: modelData.detail
                                    textFormat: Text.PlainText
                                    color: modelData.ok ? Colors.colors.textSecondary : Colors.colors.warning
                                    font.family: Colors.fontFamily
                                    font.pixelSize: Colors.metrics.fontCaption
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    wrapMode: Text.WrapAnywhere
                                }
                                Badge {
                                    text: modelData.ok ? qsTr("OK") : qsTr("Missing")
                                    tone: modelData.ok ? "success" : "warning"
                                }
                            }
                            Text {
                                visible: !modelData.ok && (modelData.hint || "") !== ""
                                text: modelData.hint || ""
                                textFormat: Text.PlainText
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontMicro
                                Layout.fillWidth: true
                                Layout.leftMargin: 20
                                wrapMode: Text.Wrap
                            }
                        }
                    }
                }

                Card {
                    Layout.fillWidth: true
                    title: qsTr("Optional engines & hooks")
                    subtitle: qsTr("Alternative OCR backends and game text hooks — only needed if you use them.")
                    Repeater {
                        model: (App.capabilities || []).filter(function(c) { return c.tier === "optional" })
                        RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: Colors.metrics.spacing12
                            StatusDot { state: modelData.ok ? "ok" : "idle" }
                            Text {
                                text: modelData.name
                                color: modelData.ok ? Colors.colors.textPrimary : Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontSmall
                                Layout.preferredWidth: 160
                                wrapMode: Text.Wrap
                            }
                            Text {
                                text: modelData.detail
                                textFormat: Text.PlainText
                                color: Colors.colors.textMuted
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                wrapMode: Text.WrapAnywhere
                            }
                            Badge {
                                text: modelData.ok ? qsTr("Ready") : qsTr("Optional")
                                tone: modelData.ok ? "success" : "muted"
                            }
                        }
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: qsTr("Providers")
                    subtitle: App.providers.count > 0
                              ? qsTr("Draft provider instances including disabled — testing uses the current settings draft.")
                              : qsTr("No providers configured. Add one in Settings → Translation.")
                    Repeater {
                        model: App.providers
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: Colors.metrics.spacing8
                            RowLayout {
                                Layout.fillWidth: true
                                ProviderRow {
                                    Layout.fillWidth: true
                                    display: model.display
                                    status: model.status
                                    detail: ""
                                }
                                Badge {
                                    text: {
                                        if (model.status === "ok") return qsTr("OK")
                                        if (model.status === "error" || model.status === "down") return qsTr("Failed")
                                        if (model.status === "checking") return qsTr("Testing")
                                        return qsTr("Not tested")
                                    }
                                    tone: {
                                        if (model.status === "ok") return "success"
                                        if (model.status === "error" || model.status === "down") return "danger"
                                        if (model.status === "checking") return "info"
                                        return "muted"
                                    }
                                }
                                Badge {
                                    text: model.enabled ? qsTr("Enabled") : qsTr("Disabled")
                                    tone: model.enabled ? "accent" : "muted"
                                }
                                AppButton {
                                    text: model.status === "checking" ? qsTr("Testing…") : qsTr("Test")
                                    variant: "ghost"
                                    enabled: model.status !== "checking"
                                    onClicked: App.testProvider(model.name)
                                }
                            }
                            Text {
                                visible: model.detail !== ""
                                text: model.detail
                                textFormat: Text.PlainText
                                color: (model.status === "error" || model.status === "down")
                                       ? Colors.colors.warning : Colors.colors.textSecondary
                                font.family: Colors.fontFamily
                                font.pixelSize: Colors.metrics.fontCaption
                                Layout.fillWidth: true
                                wrapMode: Text.WrapAnywhere
                            }
                        }
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: qsTr("Report")
                    subtitle: qsTr("Refresh or copy full diagnostic details.")
                    TextArea {
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.max(260, contentHeight + topPadding + bottomPadding)
                        readOnly: true
                        selectByMouse: true
                        activeFocusOnTab: true
                        Accessible.role: Accessible.EditableText
                        Accessible.name: qsTr("Diagnostics report")
                        Accessible.description: qsTr("Read-only diagnostic details")
                        Accessible.focusable: true
                        textFormat: TextEdit.PlainText
                        wrapMode: TextArea.Wrap
                        text: App.diagnosticsReport
                        color: Colors.colors.textSecondary
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontCaption
                        background: Rectangle {
                            radius: Colors.metrics.radiusSm
                            color: Colors.colors.inputBg
                            border.width: (parent.activeFocus || parent.visualFocus) ? 2 : 1
                            border.color: (parent.activeFocus || parent.visualFocus)
                                          ? Colors.colors.accent : Colors.colors.inputBorder
                        }
                    }
                }
                Item { Layout.preferredHeight: 1 }
            }
        }
    }
}
