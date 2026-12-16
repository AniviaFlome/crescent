import QtQuick
import QtQuick.Layouts
import Crescent 1.0

Text {
    property bool warning: false
    property bool monospace: false

    Layout.fillWidth: true
    color: warning ? Colors.colors.warning : Colors.colors.textSecondary
    font.family: monospace ? Colors.monoFamily : Colors.fontFamily
    font.pixelSize: Colors.metrics.fontCaption
    wrapMode: Text.Wrap
}
