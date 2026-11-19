import QtQuick
import QtQuick.Layouts
import Crescent 1.0

RowLayout {
    id: root
    default property alias control: controlHost.data
    property string label: ""
    property string description: ""
    property string keywords: ""
    property string resetKey: ""
    property string resetTarget: "settings"

    readonly property bool canReset: {
        if (resetKey === "")
            return false
        if (resetTarget === "profile") {
            if (resetKey.indexOf("region_") === 0)
                return false
            var pv = App.profileEditor.values[resetKey]
            if (resetKey === "interval_ms" || resetKey === "fast_tick_ms"
                    || resetKey === "image_stability_threshold"
                    || resetKey === "image_consistency_threshold")
                return Number(pv) !== 0 && pv !== "" && pv !== null
            return pv !== "" && pv !== "__inherit__"
        }
        var cur = App.settings.values[resetKey]
        var def = App.settings.defaults[resetKey]
        return JSON.stringify(cur) !== JSON.stringify(def)
    }

    Layout.fillWidth: true
    spacing: Colors.metrics.spacing12

    ColumnLayout {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: 2

        Text {
            text: root.label
            color: Colors.colors.textPrimary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontBody
            font.weight: Font.Medium
            renderType: Text.NativeRendering
            Layout.fillWidth: true
        }
        Text {
            text: root.description
            visible: root.description !== ""
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            renderType: Text.NativeRendering
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
    }

    RowLayout {
        id: controlHost
        spacing: Colors.metrics.spacing8
        Layout.alignment: Qt.AlignVCenter
    }

    ResetButton {
        visible: root.canReset
        tooltip: root.resetTarget === "profile" ? "Inherit global setting" : "Reset to default"
        Layout.alignment: Qt.AlignVCenter
        onClicked: {
            if (root.resetTarget === "profile")
                App.profileEditor.resetValue(root.resetKey)
            else
                App.settings.resetValue(root.resetKey)
        }
    }
}
