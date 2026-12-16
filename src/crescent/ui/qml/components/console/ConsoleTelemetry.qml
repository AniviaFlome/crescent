import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0
import ".."

Rectangle {
    id: root
    objectName: "metricStrip"
    property bool activeWork: false
    readonly property var chainStats: App.stats.stageStats
    readonly property bool hasReads: (App.stats.reads + App.stats.dropped) > 0

    Layout.fillWidth: true
    visible: App.settings.values.live_show_pipeline
    implicitHeight: telemetryCol.implicitHeight
    radius: Colors.metrics.radiusMd
    color: Colors.colors.mantle
    border.width: 1
    border.color: Colors.colors.border

    function stageDisplay(stat) {
        if (!stat)
            return "—"
        if (stat.last === 0 && stat.max === 0)
            return "—"
        return stat.last + " ms"
    }

    ColumnLayout {
        id: telemetryCol
        anchors.fill: parent
        spacing: 0

        // Compact 4-stage latency row
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 12
            spacing: 8

            Repeater {
                model: [
                    { label: qsTranslate("ConsolePage", "Capture"), stat: root.chainStats.capture, active: root.activeWork && (App.stage === "capture" || App.stage === "settling") },
                    { label: qsTranslate("ConsolePage", "OCR"), stat: root.chainStats.ocr, active: root.activeWork && App.stage === "ocr" },
                    { label: qsTranslate("ConsolePage", "Translate"), stat: root.chainStats.translate, active: root.activeWork && App.stage === "translate" },
                    { label: qsTranslate("ConsolePage", "Total"), stat: root.chainStats.total, active: false, accent: true }
                ]
                ColumnLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        text: modelData.label
                        color: modelData.active ? Colors.colors.accent : Colors.colors.textMuted
                        font.family: Colors.fontFamily
                        font.pixelSize: Colors.metrics.fontMicro
                        font.weight: Font.Medium
                    }
                    Text {
                        readonly property string displayVal: root.stageDisplay(modelData.stat)
                        text: displayVal
                        color: displayVal === "—" ? Colors.colors.textMuted
                               : (modelData.accent ? Colors.colors.accent : Colors.colors.textPrimary)
                        font.family: Colors.monoFamily
                        font.pixelSize: Colors.metrics.fontSmall
                        font.weight: Font.DemiBold
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 1
            color: Colors.colors.divider
        }

        // 2x2 quiet metrics grid
        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 0
            rowSpacing: 0

            MetricPanel {
                label: qsTranslate("ConsolePage", "LATENCY · 60S")
                Sparkline {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 32
                    points: App.stats.sparkline
                    lineColor: Colors.colors.success
                    refLine: root.chainStats.total.p95
                }
                caption: root.hasReads
                         ? ("p50 " + root.chainStats.total.p50 + " · p95 " + root.chainStats.total.p95)
                         : "no samples yet"
            }
            MetricPanel {
                label: qsTranslate("ConsolePage", "READABILITY")
                value: root.hasReads ? (Math.round(App.stats.readability * 100) + "%") : "—"
                valueColor: root.hasReads ? Colors.colors.success : Colors.colors.textMuted
                barValue: root.hasReads ? App.stats.readability : 0
                barColor: Colors.colors.success
                caption: App.stats.reads + " ok · " + App.stats.dropped + " drop"
            }
            MetricPanel {
                label: qsTranslate("ConsolePage", "OCR CONFIDENCE")
                value: App.lastConfidence > 0 ? Math.round(App.lastConfidence * 100) + "%" : "—"
                barValue: App.lastConfidence
                barColor: Colors.colors.accent
                caption: App.ocrEngine ? App.ocrEngine : "no read yet"
            }
            MetricPanel {
                label: qsTranslate("ConsolePage", "SESSION")
                value: {
                    var u = App.stats.uptimeSeconds
                    var m = Math.floor(u / 60)
                    var s = u % 60
                    return m + ":" + (s < 10 ? "0" : "") + s
                }
                caption: App.recentHistory.count + " lines · " + App.stats.errors + " err"
            }
        }
    }
}
