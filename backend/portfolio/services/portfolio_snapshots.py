"""
Service for building and managing daily portfolio value snapshots.

Snapshots are calculated by reconstructing positions from transactions,
fetching historical prices via ``PriceRepository`` (which uses data fetchers
internally and persists to DB), and valuing the positions via ``AssetManager.value_positions``.
"""

import logging
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
from django.contrib.auth.models import User

from base.infrastructure.db import PriceRepository
from base.infrastructure.interfaces.market_data_fetcher import CryptoDataFetcher, StockDataFetcher
from base.services import get_default_crypto_fetcher, get_default_stock_fetcher
from portfolio.models import PortfolioSnapshot, Transactions

from .asset_manager import AssetManager

logger = logging.getLogger(__name__)


def _price_dict_to_series(prices: dict[date, Decimal]) -> pd.Series:
    """Convert Dict[date, Decimal] from PriceRepository to pd.Series for _get_price_at_date."""
    if not prices:
        return pd.Series(dtype=float)
    s = pd.Series({d: float(v) for d, v in prices.items()})
    s.index = pd.DatetimeIndex(s.index)
    return s.sort_index()


class PortfolioSnapshotService:
    """Build and persist daily portfolio-value snapshots."""

    def __init__(
        self,
        currency: str = "PLN",
        stock_data_fetcher: StockDataFetcher | None = None,
        crypto_data_fetcher: CryptoDataFetcher | None = None,
        asset_manager: AssetManager | None = None,
        price_repository: PriceRepository | None = None,
    ):
        self.currency = currency
        self.stock_data_fetcher = stock_data_fetcher or get_default_stock_fetcher()
        self.crypto_data_fetcher = crypto_data_fetcher or get_default_crypto_fetcher()
        self.asset_manager = asset_manager or AssetManager(default_currency=currency)
        self.price_repository = (
            price_repository if price_repository is not None else PriceRepository()
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build_snapshots_for_user(
        self,
        user: User,
        start_date: date,
        end_date: date,
        currency: str | None = None,
    ) -> list[PortfolioSnapshot]:
        """
        Build daily snapshots for *user* from *start_date* to *end_date*.

        Existing snapshots in the range are overwritten (update_or_create).
        Returns the list of created/updated ``PortfolioSnapshot`` instances.
        """
        currency = currency or self.currency
        end_date = min(end_date, date.today())

        transactions = list(
            Transactions.objects.filter(owner=user, date__lte=end_date)
            .select_related("product")
            .order_by("date", "id")
        )

        if not transactions:
            return []

        prices = self._fetch_historical_prices(
            self._symbols_of_type(transactions, "stocks"),
            self._symbols_of_type(transactions, "cryptocurrencies"),
            start_date,
            end_date,
        )

        # Running total of net cash invested (BUY adds, SELL subtracts)
        total_invested = Decimal("0")
        tx_index = 0

        snapshots: list[PortfolioSnapshot] = []
        current = start_date
        while current <= end_date:
            # Include any transactions on or before this day in total_invested
            while tx_index < len(transactions) and transactions[tx_index].date <= current:
                total_invested += self._cash_flow(transactions[tx_index], currency)
                tx_index += 1

            snapshot, _ = PortfolioSnapshot.objects.update_or_create(
                user=user,
                date=current,
                currency=currency,
                defaults={
                    "total_value": self._value_on(transactions, prices, current, currency),
                    "total_invested": total_invested,
                },
            )
            snapshots.append(snapshot)
            current += timedelta(days=1)

        return snapshots

    @staticmethod
    def _symbols_of_type(transactions: list, asset_type: str) -> list[str]:
        """Distinct symbols of one asset type, in order of first appearance."""
        return list(
            dict.fromkeys(
                tx.product.symbol
                for tx in transactions
                if tx.product.symbol and tx.product.asset_type == asset_type
            )
        )

    def _cash_flow(self, tx: Transactions, currency: str) -> Decimal:
        """Money a transaction put in (BUY) or took out (SELL), in *currency*."""
        amount = tx.price * tx.quantity
        from_currency = tx.currency or self.asset_manager._get_native_currency(tx.product)
        if from_currency != currency:
            converted = self.asset_manager.currency_converter.convert(
                amount, from_currency, currency
            )
            if converted is not None:
                amount = converted
        return amount if tx.transactionType == Transactions.transaction_type.BUY else -amount

    def _value_on(
        self,
        transactions: list,
        prices: dict[str, pd.Series],
        day: date,
        currency: str,
    ) -> Decimal:
        """Value of the positions held on *day*, at that day's prices."""

        def get_price(symbol):
            return self._get_price_at_date(prices.get(symbol), day)

        return self.asset_manager.value_positions(
            self._reconstruct_positions(transactions, day),
            get_price,
            valuation_date=day,
            target_currency=currency,
        )

    # ------------------------------------------------------------------
    # Historical price fetching (delegates to dedicated fetchers)
    # ------------------------------------------------------------------

    def _fetch_historical_prices(
        self,
        stock_symbols: list[str],
        crypto_symbols: list[str],
        start_date: date,
        end_date: date,
    ) -> dict[str, pd.Series]:
        """
        Fetch historical prices via PriceRepository (DB + fetcher fallback).
        Returns a dict symbol -> pd.Series (date index, close prices) for use with _get_price_at_date.
        """
        result: dict[str, pd.Series] = {}
        repo = self.price_repository

        for symbol in stock_symbols:
            prices = repo.get_price_history(
                symbol,
                start_date,
                end_date,
                self.stock_data_fetcher,
            )
            result[symbol] = _price_dict_to_series(prices)

        for symbol in crypto_symbols:
            prices = repo.get_price_history(
                symbol,
                start_date,
                end_date,
                self.crypto_data_fetcher,
            )
            result[symbol] = _price_dict_to_series(prices)

        return result

    # ------------------------------------------------------------------
    # Position reconstruction
    # ------------------------------------------------------------------

    @staticmethod
    def _reconstruct_positions(
        transactions: list,
        target_date: date,
    ) -> list[dict]:
        """
        Reconstruct portfolio positions at *target_date* from the
        transaction history.

        Returns a list of dicts compatible with
        ``AssetManager.value_positions``::

            {'asset': Asset, 'quantity': float, 'purchase_date': date | None}

        ``purchase_date`` is the date of the first BUY transaction for
        that asset (needed for bond interest-accrual calculations).
        """
        # product_id → [asset, qty, purchase_date]
        positions: dict[int, list] = {}

        for tx in transactions:
            if tx.date > target_date:
                break
            pid = tx.product_id
            if pid not in positions:
                positions[pid] = [tx.product, Decimal("0"), None]

            if tx.transactionType == "B":
                positions[pid][1] += tx.quantity
                # Record the earliest BUY date
                if positions[pid][2] is None:
                    positions[pid][2] = tx.date
            else:
                positions[pid][1] -= tx.quantity

        return [
            {"asset": asset, "quantity": qty, "purchase_date": pdate}
            for asset, qty, pdate in positions.values()
        ]

    # ------------------------------------------------------------------
    # Price lookup helper
    # ------------------------------------------------------------------

    @staticmethod
    def _get_price_at_date(
        price_series: pd.Series | None,
        target_date: date,
    ) -> float | None:
        """Return the Close price on *target_date* or the most recent earlier price."""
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
                return float(val)

        earlier_mask = [d <= target_date for d in index_dates]
        if not any(earlier_mask):
            return None
        earlier = price_series.loc[earlier_mask]
        val = earlier.iloc[-1]
        return float(val) if pd.notna(val) else None


def refresh_today_snapshot(user, currency: str) -> None:
    """Rebuild today's snapshot; a failure only leaves the stored one in place."""
    today = date.today()
    try:
        PortfolioSnapshotService(currency=currency).build_snapshots_for_user(
            user, today, today, currency=currency
        )
    except Exception:
        logger.exception("Refresh today snapshot failed")
