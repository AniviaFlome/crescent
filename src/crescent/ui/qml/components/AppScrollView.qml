import QtQuick
import QtQuick.Controls

ScrollView {
    id: root
    property real wheelStepFactor: 0.9

    WheelHandler {
        acceptedDevices: PointerDevice.Mouse
        onWheel: function(event) {
            var flick = root.contentItem
            if (!flick || flick.contentHeight <= flick.height) {
                event.accepted = false
                return
            }
            var dy = event.pixelDelta.y !== 0 ? event.pixelDelta.y : event.angleDelta.y * root.wheelStepFactor
            var maxY = Math.max(0, flick.contentHeight - flick.height)
            flick.contentY = Math.max(0, Math.min(maxY, flick.contentY - dy))
            event.accepted = true
        }
    }
}
