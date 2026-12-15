import QtQuick
import Crescent 1.0

Item {
    id: root

    property int nextId: 1
    readonly property string lastMessage: {
        if (toastModel.count <= 0)
            return ""
        return String(toastModel.get(toastModel.count - 1).message || "")
    }
    Accessible.role: Accessible.AlertMessage
    Accessible.name: lastMessage
    Accessible.description: lastMessage !== "" ? qsTr("Notification") : ""
    Accessible.focusable: false
    ListModel { id: toastModel }

    function show(message) {
        var text = String(message || "").trim()
        if (!text)
            return
        // Avoid spamming duplicates if identical toast is already at the bottom.
        if (toastModel.count > 0 && toastModel.get(toastModel.count - 1).message === text) {
            toastModel.setProperty(toastModel.count - 1, "toastId", root.nextId++)
            return
        }
        while (toastModel.count >= 3)
            toastModel.remove(0)
        toastModel.append({ "toastId": root.nextId++, "message": text })
    }

    function removeById(toastId) {
        for (var i = 0; i < toastModel.count; i++) {
            if (toastModel.get(i).toastId === toastId) {
                toastModel.remove(i)
                return
            }
        }
    }

    Column {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 48
        spacing: 8
        z: 100

        Repeater {
            model: toastModel
            delegate: Toast {
                required property int toastId
                required property string message
                anchors.horizontalCenter: parent ? parent.horizontalCenter : undefined
                Component.onCompleted: show(message)
                onToastIdChanged: show(message)
                onExpired: root.removeById(toastId)
            }
        }
    }
}
