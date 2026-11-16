import QtQuick
import Crescent 1.0

Item {
    id: root

    function show(message) {
        toast.show(message)
    }

    Toast {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 48
        z: 100
    }
}
