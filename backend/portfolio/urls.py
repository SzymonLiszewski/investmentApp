from django.urls import path

from . import views

urlpatterns = [
    path(
        "import/xtb/",
        views.XtbCashOperationsImportView.as_view(),
        name="portfolio_import_xtb",
    ),
    path(
        "import/binance/",
        views.BinanceTransactionHistoryImportView.as_view(),
        name="portfolio_import_binance",
    ),
    path("transactions/", views.CreateTransaction.as_view(), name="transactions"),
    path("composition/", views.getUserAssetComposition, name="portfolio_composition"),
    path("indicators/", views.indicatorsView, name="portfolio_indicators"),
    path("value-history/", views.valueHistoryView, name="portfolio_value_history"),
    path(
        "value-history/refresh/",
        views.refreshValueHistoryView,
        name="portfolio_value_history_refresh",
    ),
    path("watchlist/", views.WatchlistView.as_view(), name="watchlist"),
    path("watchlist/<int:asset_id>/", views.WatchlistItemView.as_view(), name="watchlist_item"),
    path("update/", views.updateTransactions, name="portfolio_update"),
    path("integration/xtb/login/", views.xtbLogin, name="xtb_login"),
    path("bonds/calculate/", views.calculateBondValue, name="bonds_calculate"),
]
