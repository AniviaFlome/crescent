import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Crescent 1.0

AppComboBox {
    id: root
    property bool includeAuto: false
    property string currentLanguage: ""
    signal languageSelected(string language)

    Layout.fillWidth: true
    model: {
        var list = root.includeAuto
            ? [qsTranslate("OnboardingWizard", "Not set"),
               qsTranslate("OnboardingWizard", "Auto")].concat(App.languages)
            : [qsTranslate("OnboardingWizard", "Not set")].concat(App.languages)
        var v = root.currentLanguage
        if (root.includeAuto) {
            if (v && v.toLowerCase() !== "auto" && list.indexOf(v) < 0)
                list.push(v)
        } else if (v && list.indexOf(v) < 0) {
            list.push(v)
        }
        return list
    }
    function syncIndex() {
        var v = root.currentLanguage
        if (root.includeAuto) {
            if (!v)
                currentIndex = 0
            else if (v.toLowerCase() === "auto")
                currentIndex = 1
            else
                currentIndex = Math.max(0, model.indexOf(v))
        } else {
            currentIndex = !v ? 0 : Math.max(0, model.indexOf(v))
        }
    }
    Component.onCompleted: syncIndex()
    onModelChanged: syncIndex()
    onCurrentLanguageChanged: syncIndex()
    onActivated: {
        var chosen = root.includeAuto
            ? (currentIndex === 0 ? ""
               : (currentIndex === 1 ? "auto" : model[currentIndex]))
            : (currentIndex === 0 ? "" : model[currentIndex])
        root.languageSelected(chosen)
    }
}
