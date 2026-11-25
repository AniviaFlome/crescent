import QtQuick
import Crescent 1.0

Canvas {
    id: root

    property var points: []
    property color lineColor: Colors.colors.success
    property real lineAlpha: 0.9
    property real fillAlpha: 0.16
    // Optional dashed reference line (e.g. p95) drawn across the chart.
    property real refLine: -1

    property color emptyColor: Colors.colors.borderStrong

    onPointsChanged: requestPaint()
    onRefLineChanged: requestPaint()
    onLineColorChanged: requestPaint()
    onEmptyColorChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()

    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var W = Math.max(1, width)
        var H = Math.max(1, height)
        var n = points.length
        if (n < 1) {
            ctx.setLineDash([4, 4])
            ctx.strokeStyle = Qt.rgba(emptyColor.r, emptyColor.g, emptyColor.b, 0.7)
            ctx.lineWidth = 1
            ctx.beginPath()
            ctx.moveTo(0, Math.round(H * 0.65) + 0.5)
            ctx.lineTo(W, Math.round(H * 0.65) + 0.5)
            ctx.stroke()
            ctx.setLineDash([])
            return
        }
        var maxV = 1
        for (var i = 0; i < n; i++)
            maxV = Math.max(maxV, points[i])
        if (root.refLine >= 0)
            maxV = Math.max(maxV, root.refLine)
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

        if (root.refLine >= 0) {
            var by = py(Math.min(root.refLine, maxV))
            ctx.setLineDash([4, 3])
            ctx.strokeStyle = Qt.rgba(lineColor.r, lineColor.g, lineColor.b, 0.35)
            ctx.lineWidth = 1
            ctx.beginPath()
            ctx.moveTo(0, by)
            ctx.lineTo(W, by)
            ctx.stroke()
            ctx.setLineDash([])
        }

        ctx.beginPath()
        ctx.moveTo(px(0), py(points[0]))
        for (var k = 1; k < n; k++)
            ctx.lineTo(px(k), py(points[k]))
        ctx.strokeStyle = Qt.rgba(lineColor.r, lineColor.g, lineColor.b, lineAlpha)
        ctx.lineWidth = 1.4
        ctx.stroke()

        // Live dot: the current sample, so the instrument reads as moving.
        ctx.beginPath()
        ctx.arc(px(n - 1), py(points[n - 1]), 2.6, 0, Math.PI * 2)
        ctx.fillStyle = Qt.rgba(lineColor.r, lineColor.g, lineColor.b, 1.0)
        ctx.fill()
    }
}
