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
            return !!(App.profileEditor.overrides[resetKey])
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

    // Profile rows reserve the action slot so the fields stay column-aligned
    // whether or not a value is overridden. Global settings keep the old
    // compact behaviour: the reset button only appears when applicable.
    function doReset() {
        if (root.resetTarget === "profile")
            App.profileEditor.resetValue(root.resetKey)
        else
            App.settings.resetValue(root.resetKey)
    }

    Item {
        readonly property bool reserved: root.resetKey !== ""
                                        && root.resetTarget === "profile"
        visible: reserved
        Layout.preferredWidth: reserved ? 28 : 0
        Layout.preferredHeight: 28
        Layout.alignment: Qt.AlignVCenter

        ResetButton {
            anchors.centerIn: parent
            visible: root.canReset
            tooltip: "Revert to default"
            onClicked: root.doReset()
        }
    }

    ResetButton {
        visible: root.canReset && root.resetTarget !== "profile"
        tooltip: "Revert to default"
        Layout.alignment: Qt.AlignVCenter
        onClicked: root.doReset()
    }
}
