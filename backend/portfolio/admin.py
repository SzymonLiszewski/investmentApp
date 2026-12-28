from django.contrib import admin

from .models import PortfolioSnapshot, Transactions, UserAsset


@admin.register(UserAsset)
class UserAssetAdmin(admin.ModelAdmin):
    list_display = ('owner', 'ownedAsset', 'quantity', 'average_purchase_price', 'currency')


@admin.register(Transactions)
class TransactionsAdmin(admin.ModelAdmin):
    list_display = ('owner', 'product', 'transactionType', 'quantity', 'price', 'currency', 'date')
    list_filter = ('transactionType', 'date')


@admin.register(PortfolioSnapshot)
class PortfolioSnapshotAdmin(admin.ModelAdmin):
    list_display = ('user', 'date', 'currency', 'total_value')
    list_filter = ('currency', 'date')
