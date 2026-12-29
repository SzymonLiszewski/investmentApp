import logging
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
from django.db import transaction
from django.db.models import F
from rest_framework import serializers

from base.infrastructure.db import PriceRepository
from base.models import Asset
from base.serializers import AssetSerializer, PrivateAssetSerializer
from base.services import get_default_crypto_fetcher, get_default_stock_fetcher
from portfolio.models import PortfolioSnapshot, Transactions, UserAsset
from portfolio.services.asset_manager import AssetManager
from portfolio.services.currency_converter import CurrencyConverter
from portfolio.services.portfolio_snapshots import PortfolioSnapshotService

logger = logging.getLogger(__name__)

_BOND_TERMS = (
    "bond_type",
    "bond_series",
    "maturity_date",
    "interest_rate_type",
    "interest_rate",
    "wibor_margin",
    "inflation_margin",
    "base_interest_rate",
    "face_value",
)
# Request fields that describe the asset, in the shape get_or_create_asset takes
_ASSET_FIELDS = ("symbol", "name", "asset_type", *_BOND_TERMS)


def get_or_create_asset(
    user, *, symbol=None, name=None, asset_type=None, product_id=None, **bond_terms
):
    """
    Find an asset visible to `user` by ID, or by symbol/name and asset_type; create it
    if there is none. Bonds entered by hand are private to the user: anyone could mistype
    (or make up) their terms, so they must not reach the shared catalog.
    """
    if product_id:
        asset = Asset.objects.visible_to(user).filter(id=product_id).first()
        if asset:
            return asset

    if not (symbol or name):
        raise serializers.ValidationError(
            {
                "product": "Asset must be provided either as product ID or asset data (symbol/name, asset_type)"
            }
        )

    asset_type = asset_type or Asset.AssetType.STOCKS
    data = {"name": name, "asset_type": asset_type}
    if symbol:
        data["symbol"] = symbol

    if asset_type == Asset.AssetType.BONDS:
        terms = {key: value for key, value in bond_terms.items() if value not in (None, "")}
        if terms:
            # Never swap the given terms for those of a bond with the same name
            return _get_or_create_private_bond(user, {**data, **terms})
        return _find_asset(user, symbol, name, asset_type) or _get_or_create_private_bond(
            user, data
        )

    return (
        _find_asset(user, symbol, name, asset_type) or _validated(AssetSerializer(data=data)).save()
    )


def _find_asset(user, symbol, name, asset_type) -> Asset | None:
    """Asset with this symbol (or name, without a symbol); the user's own ones first."""
    lookup = {"symbol": symbol} if symbol else {"name": name}
    return (
        Asset.objects.visible_to(user)
        .filter(asset_type=asset_type, **lookup)
        .order_by(F("created_by").asc(nulls_last=True), "id")
        .first()
    )


def _get_or_create_private_bond(user, data) -> Asset:
    """The user's own bond with exactly these terms, so repeated entries share a position."""
    serializer = _validated(PrivateAssetSerializer(data=data))
    given = serializer.validated_data
    same = {key: given.get(key) for key in ("symbol", "name", "asset_type", *_BOND_TERMS)}
    if same["face_value"] is None:
        same["face_value"] = Asset._meta.get_field("face_value").default
    return Asset.objects.filter(created_by=user, **same).first() or serializer.save(created_by=user)


def _validated(serializer):
    if not serializer.is_valid():
        raise serializers.ValidationError({"asset": serializer.errors})
    return serializer


def get_target_currency_for_user(user) -> str:
    """
    Return the currency to use for this user: PLN, unless all their snapshots are in
    another one. Snapshots in other currencies are also saved just for viewing.
    """
    currencies = set(
        PortfolioSnapshot.objects.filter(user=user)
        .order_by()
        .values_list("currency", flat=True)
        .distinct()
    )
    return min(currencies) if currencies and "PLN" not in currencies else "PLN"


def _get_price_at_date(
    price_series: pd.Series | None,
    target_date: date,
) -> float | None:
    """
    Return the Close price on target_date, or the most recent earlier trading day,
    or the nearest next trading day if no earlier data exists.
    """
    if price_series is None or price_series.empty:
        return None

    # Use date-only comparison to avoid "Invalid comparison between dtype=datetime64 and date"
    def index_as_date(i):
        return i.date() if hasattr(i, "date") else i

    index_dates = [index_as_date(i) for i in price_series.index]
    if target_date in index_dates:
        pos = index_dates.index(target_date)
        val = price_series.iloc[pos]
        if pd.notna(val):
            return Decimal(str(float(val)))
    # Prefer most recent earlier date
    earlier_mask = [d <= target_date for d in index_dates]
    if any(earlier_mask):
        earlier = price_series.loc[earlier_mask]
        val = earlier.iloc[-1]
        if pd.notna(val):
            return Decimal(str(float(val)))
    # Fallback: nearest next trading day
    later_mask = [d > target_date for d in index_dates]
    if any(later_mask):
        later = price_series.loc[later_mask]
        val = later.iloc[0]
        if pd.notna(val):
            return Decimal(str(float(val)))
    return None


# Window (calendar days) for historical fetch: before and after target_date
_PRICE_RESOLVE_DAYS_BACK = 7
_PRICE_RESOLVE_DAYS_FORWARD = 2


def resolve_price_for_date(
    symbol: str,
    asset_type: str,
    target_date: date,
    stock_fetcher=None,
    crypto_fetcher=None,
) -> Decimal | None:
    """
    Resolve missing transaction price using PriceRepository (DB + fetcher):
    closing price for the given symbol on the given date. Fetches several days
    around the date; if there is no quote on the exact day (e.g. weekend/holiday),
    uses the previous or next available trading day.
    """
    if not symbol or asset_type not in ("stocks", "cryptocurrencies"):
        return None
    stock_fetcher = stock_fetcher or get_default_stock_fetcher()
    crypto_fetcher = crypto_fetcher or get_default_crypto_fetcher()
    start_date = target_date - timedelta(days=_PRICE_RESOLVE_DAYS_BACK)
    end_date = target_date + timedelta(days=_PRICE_RESOLVE_DAYS_FORWARD)
    repo = PriceRepository()
    if asset_type == "stocks":
        prices = repo.get_price_history(symbol, start_date, end_date, stock_fetcher)
    else:
        prices = repo.get_price_history(symbol, start_date, end_date, crypto_fetcher)
    if not prices:
        return None
    series = pd.Series({d: float(v) for d, v in prices.items()})
    series.index = pd.DatetimeIndex(series.index)
    return _get_price_at_date(series, target_date)


def _default_bond_price(user, bond: Asset, transaction_type: str, trade_date: date) -> Decimal:
    """
    Price of a bond transaction entered without one, as bonds have no market quotes:
    the face value for BUY, with the interest accrued since the first purchase for SELL.
    """
    first_purchase = None
    if transaction_type == Transactions.transaction_type.SELL:
        first_purchase = (
            Transactions.objects.filter(
                owner=user, product=bond, transactionType=Transactions.transaction_type.BUY
            )
            .order_by("date")
            .values_list("date", flat=True)
            .first()
        )
    # Without a purchase date there is no interest, only the face value
    return AssetManager()._value_bond_position(bond, Decimal("1"), first_purchase, trade_date)


def resolve_price_and_currency(
    user,
    asset,
    *,
    transaction_type: str,
    trade_date: date,
    price_value: float | Decimal | None,
    stock_fetcher=None,
    crypto_fetcher=None,
) -> tuple[Decimal, str | None]:
    """
    Return (price, currency) for a new transaction. A price that is missing or 0 is
    - for a bond: its face value, with accrued interest when selling,
    - for a stock or cryptocurrency: taken from market data and converted to the user's
      snapshot currency at the trade date's rate, or kept in its own without one.
    The returned currency is None when the given price is kept. Raises ValidationError
    if no price can be found.
    """
    price = Decimal(str(price_value)) if price_value is not None else None
    if price is not None and price > 0:
        return price, None

    if asset.asset_type == Asset.AssetType.BONDS:
        return _default_bond_price(user, asset, transaction_type, trade_date), "PLN"

    market_price = resolve_price_for_date(
        asset.symbol,
        asset.asset_type,
        trade_date,
        stock_fetcher=stock_fetcher,
        crypto_fetcher=crypto_fetcher,
    )
    if market_price is None or market_price <= 0:
        raise serializers.ValidationError(
            {"price": [f"No market price found for {trade_date}. Enter the price."]}
        )

    target_currency = get_target_currency_for_user(user)
    native_currency = AssetManager(default_currency=target_currency)._get_native_currency(asset)
    if native_currency != target_currency:
        rates = CurrencyConverter().get_daily_rates(
            native_currency, target_currency, trade_date, trade_date
        )
        if trade_date not in rates:
            logger.warning(
                "No %s/%s rate on %s, transaction price kept in %s",
                native_currency,
                target_currency,
                trade_date,
                native_currency,
            )
            return market_price, native_currency
        market_price *= rates[trade_date]
    return market_price, target_currency


def create_transaction(user, data) -> Transactions:
    """
    Create a transaction from validated TransactionSerializer data: find or create
    the asset, fill in a missing price, save, then rebuild the user's snapshots.
    """
    asset = data.get("product") or get_or_create_asset(
        user, **{name: data.get(name) for name in _ASSET_FIELDS}
    )
    price, market_currency = resolve_price_and_currency(
        user,
        asset,
        transaction_type=data.get("transactionType", Transactions.transaction_type.BUY),
        trade_date=data.get("date") or date.today(),
        price_value=data.get("price"),
    )

    fields = {
        name: data[name]
        for name in ("transactionType", "quantity", "date", "currency", "external_id")
        if name in data
    }
    if market_currency is not None:
        fields["currency"] = market_currency
    tx = record_transaction(
        owner=user,
        product=asset,
        price=price,
        **fields,
    )

    try:
        PortfolioSnapshotService().rebuild_from(user, tx.date)
    except Exception:
        logger.exception("Snapshot rebuild failed after transaction creation")
    return tx


@transaction.atomic
def record_transaction(**fields) -> Transactions:
    """
    Save a transaction and update the matching UserAsset as one unit:
    if the position update fails, the transaction is not saved either.
    """
    tx = Transactions.objects.create(**fields)
    update_user_asset(tx)
    return tx


@transaction.atomic
def update_user_asset(tx):
    """
    Update or create UserAsset from a transaction.
    Quantity: BUY adds, SELL subtracts. Selling more than is held raises
    ValidationError (HTTP 400).
    Average purchase price: updated incrementally on BUY as weighted average
    (prev_avg * prev_qty + price * buy_qty) / (prev_qty + buy_qty); unchanged on SELL.
    If the new transaction's currency differs from the existing position currency,
    average and currency are recomputed from all transactions (via cost basis).
    """
    # Lock the position until commit, so concurrent updates wait instead of
    # overwriting each other
    user_product, created = UserAsset.objects.select_for_update().get_or_create(
        owner=tx.owner,
        ownedAsset=tx.product,
    )
    am = AssetManager()
    is_buy = tx.transactionType == Transactions.transaction_type.BUY
    delta = tx.quantity if is_buy else -tx.quantity
    prev_qty = Decimal("0") if created else user_product.quantity
    new_quantity = prev_qty + delta
    if new_quantity < 0:
        raise serializers.ValidationError(
            {
                "quantity": [
                    f"Cannot sell {tx.quantity.normalize():f}: only {prev_qty.normalize():f} held."
                ]
            }
        )

    tx_currency = (tx.currency or "").strip() or am._get_native_currency(tx.product)

    if new_quantity == 0:
        user_product.quantity = Decimal("0")
        user_product.average_purchase_price = None
        user_product.currency = None
        user_product.save()
        return user_product

    # Different currency than existing position → full recalc from all transactions
    existing_currency = (user_product.currency or "").strip()
    if not created and existing_currency and tx_currency and existing_currency != tx_currency:
        cost_basis = am._get_cost_basis(tx.owner, tx.product, new_quantity)
        if cost_basis is not None and cost_basis > 0:
            user_product.average_purchase_price = cost_basis / new_quantity
            user_product.currency = tx_currency
        else:
            user_product.average_purchase_price = None
            user_product.currency = None
        user_product.quantity = new_quantity
        user_product.save()
        return user_product

    # Incremental update: BUY = weighted average, SELL = average unchanged
    if is_buy:
        if created or user_product.average_purchase_price is None or not existing_currency:
            user_product.average_purchase_price = tx.price
            user_product.currency = tx_currency or user_product.currency
        else:
            prev_avg = user_product.average_purchase_price
            buy_qty = tx.quantity
            buy_cost = tx.price * buy_qty
            new_qty = prev_qty + buy_qty
            user_product.average_purchase_price = (prev_avg * prev_qty + buy_cost) / new_qty
    # SELL: average and currency unchanged, only quantity already reduced to new_quantity

    user_product.quantity = new_quantity
    user_product.save()
    return user_product
