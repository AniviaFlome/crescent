import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    id: root
    property var bindings: []

    Layout.fillWidth: true
    spacing: 10

    Repeater {
        model: root.bindings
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
            OnboardingShortcutField {
                fieldKey: modelData.key
                accessibleLabel: modelData.label
            }
        }
    }
}
