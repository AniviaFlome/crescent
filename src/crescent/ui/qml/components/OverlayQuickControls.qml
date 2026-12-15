import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    id: root
    objectName: "overlayQuickControls"

    property string objectNamePrefix: "overlay"
    property bool showHint: true
    property var positionPresets: [
        { key: "above", label: "Above", suffix: "Above" },
        { key: "below", label: "Below", suffix: "Below" },
        { key: "top", label: "Top", suffix: "Top" },
        { key: "bottom", label: "Bottom", suffix: "Bottom" },
        { key: "manual", label: "Manual", suffix: "Manual" },
        { key: "inplace", label: "In-place", suffix: "Inplace" }
    ]

    spacing: 10

    RowLayout {
        Layout.fillWidth: true
        spacing: 6

        Text {
            Layout.fillWidth: true
            text: "Font size"
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            font.weight: Font.DemiBold
        }
        AppButton {
            objectName: root.objectNamePrefix + "FontDecreaseButton"
            text: "−"
            variant: "secondary"
            compact: true
            implicitWidth: 32
            enabled: App.overlayFontPt > 8
            onClicked: App.adjustOverlayFont(-1)
            Accessible.name: "Decrease overlay font size"
        }
        Text {
            objectName: root.objectNamePrefix + "FontValue"
            Layout.preferredWidth: 44
            horizontalAlignment: Text.AlignHCenter
            text: App.overlayFontPt + " pt"
            color: Colors.colors.textPrimary
            font.family: Colors.monoFamily
            font.pixelSize: Colors.metrics.fontCaption
            font.weight: Font.DemiBold
        }
        AppButton {
            objectName: root.objectNamePrefix + "FontIncreaseButton"
            text: "+"
            variant: "secondary"
            compact: true
            implicitWidth: 32
            enabled: App.overlayFontPt < 64
            onClicked: App.adjustOverlayFont(1)
            Accessible.name: "Increase overlay font size"
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 4

        Text {
            text: "Position"
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            font.weight: Font.DemiBold
        }
        Flow {
            Layout.fillWidth: true
            spacing: 4

            Repeater {
                model: root.positionPresets
                AppButton {
                    required property var modelData
                    objectName: root.objectNamePrefix + "Anchor" + modelData.suffix
                    text: modelData.label
                    variant: App.overlayAnchor === modelData.key ? "primary" : "ghost"
                    compact: true
                    onClicked: App.setOverlayAnchor(modelData.key)
                    Accessible.name: "Position overlay " + modelData.label
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6

        Text {
            text: "Nudge"
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            font.weight: Font.DemiBold
        }
        Item { Layout.fillWidth: true }
        AppButton {
            objectName: root.objectNamePrefix + "NudgeUp"
            text: "↑"
            variant: "ghost"
            compact: true
            implicitWidth: 30
            onClicked: App.nudgeOverlay(0, -16)
            Accessible.name: "Nudge overlay up"
        }
        AppButton {
            objectName: root.objectNamePrefix + "NudgeDown"
            text: "↓"
            variant: "ghost"
            compact: true
            implicitWidth: 30
            onClicked: App.nudgeOverlay(0, 16)
            Accessible.name: "Nudge overlay down"
        }
        AppButton {
            objectName: root.objectNamePrefix + "NudgeLeft"
            text: "←"
            variant: "ghost"
            compact: true
            implicitWidth: 30
            onClicked: App.nudgeOverlay(-16, 0)
            Accessible.name: "Nudge overlay left"
        }
        AppButton {
            objectName: root.objectNamePrefix + "NudgeRight"
            text: "→"
            variant: "ghost"
            compact: true
            implicitWidth: 30
            onClicked: App.nudgeOverlay(16, 0)
            Accessible.name: "Nudge overlay right"
        }
        AppButton {
            objectName: root.objectNamePrefix + "MoveButton"
            text: "Move…"
            iconName: "crosshair"
            variant: "ghost"
            compact: true
            onClicked: App.pickOverlayPosition()
            Accessible.name: "Move overlay with mouse"
        }
    }

    Text {
        Layout.fillWidth: true
        visible: root.showHint
        text: "Adjusts the live overlay immediately and saves the change."
        color: Colors.colors.textMuted
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontMicro
        wrapMode: Text.Wrap
    }
}
