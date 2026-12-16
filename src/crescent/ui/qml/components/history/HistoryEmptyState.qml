import QtQuick
import Crescent 1.0
import ".."

EmptyState {
    iconName: "history"
    title: App.historyModel.count > 0 ? qsTranslate("HistoryPage", "No matching lines") : qsTranslate("HistoryPage", "No lines yet")
    description: App.historyModel.count > 0
        ? qsTranslate("HistoryPage", "Try another search, provider or session filter.")
        : qsTranslate("HistoryPage", "Start translating to keep a transcript here.")
    actionText: App.historyModel.count > 0 ? qsTranslate("HistoryPage", "Clear filters") : qsTranslate("HistoryPage", "Open console")
    onActionClicked: {
        if (App.historyModel.count > 0) {
            App.historyFilter.setSearchText("")
            App.historyFilter.setProviderFilter("all")
            App.historyFilter.setSessionOnly(false)
        } else {
            App.setCurrentPage(0)
        }
    }
}
