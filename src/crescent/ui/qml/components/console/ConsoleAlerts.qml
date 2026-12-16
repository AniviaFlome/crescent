import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import ".."

ColumnLayout {
    Layout.fillWidth: true
    Layout.leftMargin: 16
    Layout.rightMargin: 16
    Layout.topMargin: 12
    spacing: 8
    visible: App.errorText !== ""
             || App.overlayOverlapsRegion || App.captureOverlapsApp || App.regionStale

    Banner {
        Layout.fillWidth: true
        visible: App.errorText !== ""
        text: App.errorText
        tone: "danger"
        actionText: qsTranslate("ConsolePage", "Diagnostics")
        onActionClicked: App.setCurrentPage(4)
        onDismissed: App.clearError()
    }

    Banner {
        objectName: "regionStaleBanner"
        Layout.fillWidth: true
        visible: App.regionStale
        text: (App.portalPinned && App.portalSourceType === "window")
              ? qsTranslate("ConsolePage", "The saved region is screen-based, but the pinned window expects window-local coordinates. Pick the window part again.")
              : qsTranslate("ConsolePage", "The saved region belongs to a pinned window. Pin a window, or pick a screen region again.")
        tone: "warning"
        actionText: qsTranslate("ConsolePage", "Pick region")
        onActionClicked: App.pickRegion()
        onDismissed: App.dismissRegionStale()
    }

    Banner {
        objectName: "overlayOverlapBanner"
        Layout.fillWidth: true
        visible: App.overlayOverlapsRegion
        text: qsTranslate("ConsolePage", "The overlay overlaps the capture region — it may feed back into OCR.")
        tone: "warning"
        actionText: qsTranslate("ConsolePage", "Move overlay")
        onActionClicked: App.pickOverlayPosition()
        onDismissed: App.dismissOverlap()
    }

    Banner {
        objectName: "captureOverlapAppBanner"
        Layout.fillWidth: true
        visible: App.captureOverlapsApp
        text: qsTranslate("ConsolePage", "The capture region covers Crescent itself — you're OCR'ing the app's own text. Move it onto the game.")
        tone: "danger"
        actionText: qsTranslate("ConsolePage", "Pick region")
        onActionClicked: App.pickRegion()
        onDismissed: App.dismissAppOverlap()
    }
}
