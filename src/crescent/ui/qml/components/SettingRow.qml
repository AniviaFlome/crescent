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
            wrapMode: Text.Wrap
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

    // Profile rows reserve the action slot so the fields stay column-aligned
    // whether or not a value is overridden. Global settings keep the old
    // compact behaviour: the reset button only appears when applicable.
    // The slot sits left of the control so the control itself stays flush
    // with the card's right edge and lines up across rows.
    function doReset() {
        if (root.resetTarget === "profile")
            App.profileEditor.resetValue(root.resetKey)
        else
            App.settings.resetValue(root.resetKey)
    }

    Item {
        readonly property bool reserved: root.resetKey !== ""
                                        && root.resetTarget === "profile"
        visible: reserved || root.canReset
        Layout.preferredWidth: (reserved || root.canReset) ? 28 : 0
        Layout.preferredHeight: 28
        Layout.alignment: Qt.AlignVCenter

        ResetButton {
            anchors.centerIn: parent
            visible: root.canReset
            tooltip: qsTr("Revert to default")
            onClicked: root.doReset()
        }
    }

    RowLayout {
        id: controlHost
        spacing: Colors.metrics.spacing8
        Layout.alignment: Qt.AlignVCenter
    }
}
