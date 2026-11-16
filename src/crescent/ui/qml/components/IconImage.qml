import QtQuick
import Crescent 1.0

Item {
    id: root
    property string name: ""
    property color color: Colors.colors.textSecondary
    property int size: 20

    implicitWidth: size
    implicitHeight: size

    Image {
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height)
        height: Math.min(parent.width, parent.height)
        source: root.name
                ? "image://icons/" + root.name + "?color=" + root.color.toString()
                : ""
        sourceSize.width: Math.max(1, root.size * 2)
        sourceSize.height: Math.max(1, root.size * 2)
        fillMode: Image.PreserveAspectFit
        smooth: true
        verticalAlignment: Image.AlignVCenter
        horizontalAlignment: Image.AlignHCenter
    }
}
