import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "components"
import "pages"

ApplicationWindow {
    id: window

    visible: !App.startMinimized
    width: 1180
    height: 780
    minimumWidth: 960
    minimumHeight: 640
    title: qsTr("Crescent — ") + App.activeProfile
    color: Colors.colors.windowBg

    Component.onCompleted: Colors.setReducedMotion(!!App.settings.values.reduce_motion)

    Connections {
        target: App.settings
        function onValuesChanged() {
            Colors.setReducedMotion(!!App.settings.values.reduce_motion)
        }
    }

    palette.window: Colors.colors.base
    palette.windowText: Colors.colors.textPrimary
    palette.base: Colors.colors.inputBg
    palette.alternateBase: Colors.colors.surface0
    palette.text: Colors.colors.textPrimary
    palette.button: Colors.colors.inputBg
    palette.buttonText: Colors.colors.textPrimary
    palette.highlight: Colors.colors.accent
    palette.highlightedText: Colors.colors.onAccent
    palette.placeholderText: Colors.colors.textMuted
    palette.toolTipBase: Colors.colors.mantle
    palette.toolTipText: Colors.colors.textPrimary
    palette.mid: Colors.colors.border
    palette.dark: Colors.colors.crust
    palette.shadow: Colors.colors.shadow

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        HeaderBar {
            Layout.fillWidth: true
        }

        AppTabBar {
            Layout.fillWidth: true
        }

        // Pages are loaded lazily on first visit and then kept alive (cached)
        // so high-frequency state/model updates never re-create or reload QML
        // page subtrees. The initial page still loads synchronously.
        // `active` is driven imperatively (not bound to Loader.status) to
        // avoid a QML binding loop warning.
        component CachedPageLoader: Loader {
            property int page: 0
            active: false
            Layout.fillWidth: true
            Layout.fillHeight: true
            function ensureLoaded() {
                if (!active && App.currentPage === page)
                    active = true
            }
            Component.onCompleted: ensureLoaded()
            Connections {
                target: App
                function onStateChanged() { ensureLoaded() }
            }
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: App.currentPage

            CachedPageLoader {
                objectName: "pageLoader0"
                page: 0
                source: "pages/ConsolePage.qml"
            }
            CachedPageLoader {
                objectName: "pageLoader1"
                page: 1
                source: "pages/ProfilesPage.qml"
            }
            CachedPageLoader {
                objectName: "pageLoader2"
                page: 2
                source: "pages/HistoryPage.qml"
            }
            CachedPageLoader {
                objectName: "pageLoader3"
                page: 3
                source: "pages/SettingsPage.qml"
            }
            CachedPageLoader {
                objectName: "pageLoader4"
                page: 4
                source: "pages/DiagnosticsPage.qml"
            }
        }

        StatusBar {
            Layout.fillWidth: true
        }
    }

    OnboardingWizard {
        id: onboardingWizard
        z: 80
    }

    QuickTranslatePanel {
        id: quickTranslatePanel
        z: 70
    }

    DropArea {
        id: fileDropArea
        objectName: "fileDropArea"
        anchors.fill: parent
        enabled: !App.quickTranslateVisible
        onDropped: function(drop) { App.handleDroppedUrls(drop.urls) }
    }

    ToastHost {
        id: toastHost
        parent: Overlay.overlay
        anchors.fill: parent
        z: 100
    }

    CommandPalette { id: commandPalette }

    Connections {
        target: App
        function onToastRequested(message) { toastHost.show(message) }
        function onMinimizeRequested() {
            // Tray hide is compositor-independent. showMinimized() is only
            // the fallback when no StatusNotifierWatcher is running.
            if (App.trayAvailable)
                window.hide()
            else
                window.showMinimized()
        }
        function onToggleWindowRequested() {
            if (window.visible && window.visibility !== Window.Minimized) {
                window.hide()
            } else {
                if (window.visibility === Window.Minimized)
                    window.showNormal()
                else
                    window.show()
                window.raise()
                window.requestActivate()
            }
        }
    }

    Shortcut { sequence: App.shortcuts.capture; enabled: !App.hotkeyCaptureActive && !App.globalHotkeyBound; onActivated: App.triggerCapture() }
    Shortcut { sequence: App.shortcuts.pause; enabled: !App.hotkeyCaptureActive; onActivated: App.togglePause() }
    Shortcut { sequence: App.shortcuts.overlay; enabled: !App.hotkeyCaptureActive; onActivated: App.toggleOverlay() }
    Shortcut { sequence: App.shortcuts.region; enabled: !App.hotkeyCaptureActive; onActivated: App.pickRegion() }
    Shortcut {
        sequence: App.shortcuts.palette
        enabled: !App.hotkeyCaptureActive
        onActivated: {
            if (commandPalette.visible) {
                commandPalette.close()
            } else {
                commandPalette.previousFocus = window.activeFocusItem
                commandPalette.open()
            }
        }
    }
    Shortcut { sequence: App.shortcuts.minimize; enabled: !App.hotkeyCaptureActive; onActivated: App.minimizeWindow() }

    onClosing: function(close) {
        if (App.closeToTray && App.trayAvailable) {
            close.accepted = false
            window.hide()
        } else {
            App.quitApp()
        }
    }
}
