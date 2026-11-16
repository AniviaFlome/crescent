import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import "components"
import "pages"

ApplicationWindow {
    id: window

    visible: true
    width: 1100
    height: 720
    minimumWidth: 960
    minimumHeight: 640
    title: "Crescent — " + App.activeProfile
    color: Colors.colors.windowBg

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

    property int sidebarWidth: width < 1000
                                ? Colors.metrics.sidebarCollapsed
                                : Colors.metrics.sidebarWidth
    property bool collapsed: sidebarWidth === Colors.metrics.sidebarCollapsed

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Sidebar {
            Layout.fillHeight: true
            Layout.preferredWidth: window.sidebarWidth
            collapsed: window.collapsed
            currentPage: App.currentPage
            onPageSelected: function(index) { App.setCurrentPage(index) }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: App.currentPage

                LivePage {}
                ProfilesPage {}
                HistoryPage {}
                SettingsPage {}
                DiagnosticsPage {}
            }

            StatusBar {
                Layout.fillWidth: true
            }
        }
    }

    ToastHost {
        id: toastHost
        anchors.fill: parent
    }

    CommandPalette { id: commandPalette }

    Connections {
        target: App
        function onToastRequested(message) { toastHost.show(message) }
    }

    Shortcut { sequence: "F8"; onActivated: App.ocrOnce() }
    Shortcut { sequence: "F9"; onActivated: App.togglePause() }
    Shortcut { sequence: "F10"; onActivated: App.toggleOverlay() }
    Shortcut { sequence: "F7"; onActivated: App.pickRegion() }
    Shortcut { sequence: "Ctrl+K"; onActivated: commandPalette.open() }

    Component.onCompleted: {
        if (App.startMinimized)
            window.showMinimized()
    }
}
