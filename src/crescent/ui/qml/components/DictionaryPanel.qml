import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

ColumnLayout {
    id: root
    objectName: "dictionaryPanel"

    property bool showDivider: true
    property bool showHeader: true
    property bool closeable: true
    signal closeRequested()

    spacing: 8

    function syncSource() {
        var idx = (App.dictSourceChoices || []).indexOf(App.dictSource)
        if (sourceCombo.currentIndex !== Math.max(0, idx))
            sourceCombo.currentIndex = Math.max(0, idx)
    }

    function syncTokenizer() {
        var value = !!App.dictTokenizerEnabled
        if (tokenizerSwitch.checked !== value)
            tokenizerSwitch.checked = value
    }

    function syncQueryField() {
        if (dictQueryField.activeFocus)
            return
        var q = App.dictQuery || ""
        if (dictQueryField.text !== q)
            dictQueryField.text = q
    }

    function tokenText(tokens) {
        var arr = tokens || []
        var out = []
        for (var i = 0; i < arr.length; i++) {
            var token = arr[i] || {}
            var surface = String(token.surface || "")
            var reading = String(token.reading || "")
            out.push(reading !== "" && reading !== surface
                     ? surface + "(" + reading + ")" : surface)
        }
        return out.join(" · ")
    }

    Connections {
        target: App
        function onStateChanged() {
            root.syncSource()
            root.syncTokenizer()
            root.syncQueryField()
        }
    }

    Component.onCompleted: {
        root.syncSource()
        root.syncTokenizer()
        root.syncQueryField()
    }

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 1
        visible: root.showDivider
        color: Colors.colors.divider
    }

    RowLayout {
        Layout.fillWidth: true
        visible: root.showHeader
        spacing: 8

        Text {
            Layout.fillWidth: true
            text: qsTr("Dictionary") + (App.dictQuery ? " · " + App.dictQuery : "")
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
        Badge {
            visible: App.dictLookupBusy
            text: qsTr("Looking up…")
            tone: "accent"
        }
        IconButton {
            visible: root.closeable
            iconName: "x"
            tooltip: qsTr("Close dictionary")
            implicitWidth: 22
            implicitHeight: 22
            iconSize: 12
            onClicked: root.closeRequested()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6

        AppTextField {
            id: dictQueryField
            objectName: "dictLookupField"
            Layout.fillWidth: true
            Layout.minimumWidth: 100
            implicitHeight: 30
            placeholderText: qsTr("Look up a word…")
            Accessible.name: qsTr("Dictionary lookup word")
            onAccepted: {
                if (text.trim() !== "" && !App.dictLookupBusy)
                    App.lookupWord(text)
            }
        }
        AppButton {
            objectName: "dictLookupButton"
            text: App.dictLookupBusy ? qsTr("Looking up…") : qsTr("Look up")
            iconName: "search"
            variant: "secondary"
            compact: true
            loading: App.dictLookupBusy
            enabled: !App.dictLookupBusy && dictQueryField.text.trim() !== ""
            onClicked: App.lookupWord(dictQueryField.text)
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Text {
            text: qsTr("Source")
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontMicro
            font.weight: Font.Medium
        }
        AppComboBox {
            id: sourceCombo
            objectName: "dictSourceCombo"
            Layout.preferredWidth: 146
            implicitHeight: 30
            model: App.dictSourceChoices
            displayFor: function(name) {
                if (name === "offline") return qsTr("Offline only")
                if (name === "jmdict") return qsTr("JMdict/EDICT")
                if (name === "yomitan") return qsTr("Yomitan")
                if (name === "jisho") return qsTr("Jisho (online)")
                return qsTr("Auto")
            }
            Accessible.name: qsTr("Dictionary source")
            onActivated: App.setDictSource(model[currentIndex])
        }
        AppSwitch {
            id: tokenizerSwitch
            objectName: "dictTokenizerSwitch"
            text: qsTr("Tokens")
            checked: !!App.dictTokenizerEnabled
            onToggled: App.setDictTokenizerEnabled(checked)
            Accessible.name: qsTr("Japanese tokens and furigana")
        }
        Item { Layout.fillWidth: true }
        Badge {
            text: App.dictTokenizerAvailable ? qsTr("Tokenizer ready") : qsTr("Tokenizer unavailable")
            tone: App.dictTokenizerAvailable ? "success" : "muted"
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Badge {
            text: App.dictJmdictAvailable ? qsTr("JMdict ready") : qsTr("JMdict missing")
            tone: App.dictJmdictAvailable ? "success" : "muted"
        }
        Text {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: App.dictJmdictDetail
            textFormat: Text.PlainText
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            elide: Text.ElideMiddle
        }
        AppButton {
            objectName: "dictRefreshButton"
            text: qsTr("Refresh")
            iconName: "refresh-cw"
            variant: "ghost"
            compact: true
            enabled: !App.dictBusy
            onClicked: App.refreshDictStatus()
        }
        AppButton {
            objectName: "dictDownloadButton"
            text: App.dictBusy && App.dictOperation === "download" ? qsTr("Downloading…")
                  : (App.dictJmdictAvailable ? qsTr("Update") : qsTr("Download"))
            iconName: "download"
            variant: "secondary"
            compact: true
            loading: App.dictBusy && (App.dictOperation === "download"
                                      || App.dictOperation === "update")
            enabled: !App.dictBusy
            onClicked: App.dictJmdictAvailable ? App.updateJmdict()
                                               : App.downloadJmdict()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Text {
            Layout.fillWidth: true
            text: App.yomitanDictionaries.length === 0
                  ? qsTr("No Yomitan dictionaries imported yet.")
                  : App.yomitanDictionaries.length + qsTr(" Yomitan dictionary file(s)")
            color: Colors.colors.textMuted
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
            wrapMode: Text.Wrap
        }
        AppButton {
            objectName: "dictImportButton"
            text: App.dictBusy && App.dictOperation === "import"
                  ? qsTr("Importing…") : qsTr("Import ZIP…")
            iconName: "upload"
            variant: "secondary"
            compact: true
            loading: App.dictBusy && App.dictOperation === "import"
            enabled: !App.dictBusy
            onClicked: App.importYomitanDialog()
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 4
        visible: App.yomitanDictionaries.length > 0

        Repeater {
            model: App.yomitanDictionaries
            RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: (modelData.title || modelData.name || modelData.id || "")
                          + (modelData.entries ? " · " + modelData.entries + qsTr(" entries") : "")
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    elide: Text.ElideRight
                }
                AppButton {
                    text: qsTr("Remove")
                    variant: "ghostDanger"
                    compact: true
                    enabled: !App.dictBusy
                    onClicked: App.removeYomitan(modelData.id || modelData.title || "")
                }
            }
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 4
        visible: App.dictBusy

        Text {
            objectName: "dictBusyText"
            Layout.fillWidth: true
            text: App.dictOperation === "import" ? qsTr("Importing Yomitan dictionary…")
                  : (App.dictOperation === "remove" ? qsTr("Removing Yomitan dictionary…")
                     : (App.dictOperation === "update" ? qsTr("Updating offline dictionary…")
                        : (App.dictOperation === "download" ? qsTr("Downloading offline dictionary…")
                           : qsTr("Dictionary operation in progress…"))))
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
        }
        ProgressBar {
            objectName: "dictProgressBar"
            Layout.fillWidth: true
            Layout.preferredHeight: 4
            indeterminate: true
            background: Rectangle {
                implicitHeight: 4
                radius: 2
                color: Colors.colors.surface1
            }
            contentItem: Item {
                Rectangle {
                    width: parent.width * 0.35
                    height: parent.height
                    radius: 2
                    color: Colors.colors.accent
                }
            }
        }
    }

    Banner {
        objectName: "dictErrorBanner"
        Layout.fillWidth: true
        visible: App.dictError !== ""
        text: App.dictError
        tone: "danger"
        onDismissed: App.clearDictError()
    }

    Text {
        objectName: "dictLookupErrorText"
        Layout.fillWidth: true
        visible: App.dictLookupError !== ""
        text: App.dictLookupError
        textFormat: Text.PlainText
        color: Colors.colors.warning
        font.family: Colors.fontFamily
        font.pixelSize: Colors.metrics.fontCaption
        wrapMode: Text.Wrap
    }

    RowLayout {
        Layout.fillWidth: true
        visible: App.dictLookupBusy
        spacing: 8
        Text {
            objectName: "dictLookupProgressText"
            Layout.fillWidth: true
            text: qsTr("Looking up…")
            color: Colors.colors.textSecondary
            font.family: Colors.fontFamily
            font.pixelSize: Colors.metrics.fontCaption
        }
    }

    Repeater {
        model: App.dictResults
        Rectangle {
            required property var modelData
            Layout.fillWidth: true
            implicitHeight: rowColumn.implicitHeight + 16
            radius: Colors.metrics.radiusSm
            color: Colors.colors.surface0
            border.width: 1
            border.color: Colors.colors.border

            ColumnLayout {
                id: rowColumn
                anchors.fill: parent
                anchors.margins: 8
                spacing: 2

                Text {
                    Layout.fillWidth: true
                    text: (modelData.word || "")
                          + (modelData.reading && modelData.reading !== modelData.word
                             ? "  (" + modelData.reading + ")" : "")
                    color: Colors.colors.textPrimary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontSmall
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                }
                Text {
                    visible: !!(modelData.furigana || "")
                    Layout.fillWidth: true
                    text: modelData.furigana || ""
                    color: Colors.colors.accent
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    wrapMode: Text.Wrap
                }
                Text {
                    visible: (modelData.tokens || []).length > 0
                    Layout.fillWidth: true
                    text: root.tokenText(modelData.tokens)
                    color: Colors.colors.textMuted
                    font.family: Colors.monoFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    wrapMode: Text.Wrap
                }
                Text {
                    Layout.fillWidth: true
                    text: (modelData.meanings || []).join(" · ")
                    color: Colors.colors.textSecondary
                    font.family: Colors.fontFamily
                    font.pixelSize: Colors.metrics.fontCaption
                    wrapMode: Text.Wrap
                }
                Text {
                    visible: (modelData.parts || []).length > 0
                           || (modelData.source || "") !== ""
                           || (modelData.dictionary || "") !== ""
                    Layout.fillWidth: true
                    text: (modelData.parts || []).join(", ")
                          + ((modelData.parts || []).length > 0
                             && (modelData.source || "" || modelData.dictionary || "") !== "" ? " · " : "")
                          + (modelData.source || "")
                          + (modelData.dictionary ? " · " + modelData.dictionary : "")
                    color: Colors.colors.textMuted
                    font.family: Colors.monoFamily
                    font.pixelSize: Colors.metrics.fontMicro
                    wrapMode: Text.Wrap
                }
            }
        }
    }
}
