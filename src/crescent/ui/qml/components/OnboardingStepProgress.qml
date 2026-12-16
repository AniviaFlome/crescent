import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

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
