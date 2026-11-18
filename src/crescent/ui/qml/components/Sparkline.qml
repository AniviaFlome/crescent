import QtQuick
import Crescent 1.0

Canvas {
    id: root

    property var points: []
    property color lineColor: Colors.colors.success
    property real lineAlpha: 0.9
    property real fillAlpha: 0.16

    onPointsChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()

    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var n = points.length
        if (n < 1)
            return
        var W = Math.max(1, width)
        var H = Math.max(1, height)
        var maxV = 1
        for (var i = 0; i < n; i++)
            maxV = Math.max(maxV, points[i])
        var stepX = n > 1 ? W / (n - 1) : 0
        var px = function(i) { return n > 1 ? i * stepX : W / 2 }
        var py = function(v) { return H - 3 - (v / maxV) * (H - 6) }

        ctx.beginPath()
        ctx.moveTo(px(0), py(points[0]))
        for (var j = 1; j < n; j++)
            ctx.lineTo(px(j), py(points[j]))
        ctx.lineTo(px(n - 1), H)
        ctx.lineTo(px(0), H)
        ctx.closePath()
        ctx.fillStyle = Qt.rgba(lineColor.r, lineColor.g, lineColor.b, fillAlpha)
        ctx.fill()

        ctx.beginPath()
        ctx.moveTo(px(0), py(points[0]))
        for (var k = 1; k < n; k++)
            ctx.lineTo(px(k), py(points[k]))
        ctx.strokeStyle = Qt.rgba(lineColor.r, lineColor.g, lineColor.b, lineAlpha)
        ctx.lineWidth = 1.4
        ctx.stroke()
    }
}
