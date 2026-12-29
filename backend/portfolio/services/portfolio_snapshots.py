"""
Service for building and managing daily portfolio value snapshots.

Snapshots are calculated by reconstructing positions from transactions,
fetching historical prices via ``PriceRepository`` (which uses data fetchers
internally and persists to DB), and valuing the positions via ``AssetManager.value_positions``.
"""

import logging
from datetime import date, timedelta
from decimal import Decimal

from celery.exceptions import SoftTimeLimitExceeded
from django.contrib.auth.models import User
from django.db import transaction

from base.infrastructure.db import PriceRepository
from base.infrastructure.interfaces.market_data_fetcher import CryptoDataFetcher, StockDataFetcher
from base.services import get_default_crypto_fetcher, get_default_stock_fetcher
from portfolio.models import PortfolioSnapshot, Transactions

from .asset_manager import AssetManager

logger = logging.getLogger(__name__)


# Prices are read from this many days before the first snapshot, so a range that
# starts on a weekend or holiday still has an earlier close to use.
_PRICE_LOOKBACK_DAYS = 10


def _fill_forward(
    prices: dict[date, Decimal], start_date: date, end_date: date
) -> dict[date, Decimal]:
    """Price for every day of the range: that day's close or the last earlier one."""
    filled: dict[date, Decimal] = {}
    last = None
    day = start_date
    while day <= end_date:
        last = prices.get(day, last)
        if last is not None:
            filled[day] = last
        day += timedelta(days=1)
    return filled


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

        Existing snapshots in the range are overwritten.
        Returns the list of created/updated ``PortfolioSnapshot`` instances.

        Rebuilds of one user run one at a time and read the transactions only once
        it is their turn, so an older rebuild cannot overwrite newer results.
        """
        currency = currency or self.currency
        end_date = min(end_date, date.today())

        # Prices are shared between users: fetch them before the transaction, so that
        # two users' rebuilds don't hold price rows the other one is waiting for.
        prices = self._fetch_missing_prices(
            {}, self._transactions_until(user, end_date), start_date, end_date
        )
        with transaction.atomic():
            # no_key: a plain FOR UPDATE would also block saving new transactions,
            # which reference the user row
            User.objects.select_for_update(no_key=True).get(pk=user.pk)
            transactions = self._transactions_until(user, end_date)
            if not transactions:
                return []
            # Usually nothing: only assets added since the first read
            prices = self._fetch_missing_prices(prices, transactions, start_date, end_date)
            return PortfolioSnapshot.objects.bulk_create(
                self._daily_snapshots(user, transactions, prices, start_date, end_date, currency),
                update_conflicts=True,
                unique_fields=["user", "date", "currency"],
                update_fields=["total_value", "total_invested"],
            )

    def fill_snapshots_to_today(self, user: User) -> list[PortfolioSnapshot]:
        """
        Add the days missing since the user's last snapshot. That last day is rebuilt
        too, as it may have been saved before the day ended.
        """
        last_day = (
            PortfolioSnapshot.objects.filter(user=user, currency=self.currency)
            .order_by("-date")
            .values_list("date", flat=True)
            .first()
        )
        start_date = last_day or (
            user.transactions.order_by("date").values_list("date", flat=True).first()
        )
        if start_date is None:
            return []
        return self.build_snapshots_for_user(user, start_date, date.today())

    @staticmethod
    def _transactions_until(user: User, end_date: date) -> list[Transactions]:
        return list(
            Transactions.objects.filter(owner=user, date__lte=end_date)
            .select_related("product")
            .order_by("date", "id")
        )

    def _daily_snapshots(
        self,
        user: User,
        transactions: list[Transactions],
        prices: dict[str, dict[date, Decimal]],
        start_date: date,
        end_date: date,
        currency: str,
    ) -> list[PortfolioSnapshot]:
        """Unsaved snapshots for each day of the range."""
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

            snapshots.append(
                PortfolioSnapshot(
                    user=user,
                    date=current,
                    currency=currency,
                    total_value=self._value_on(transactions, prices, current, currency),
                    total_invested=total_invested,
                )
            )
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
        prices: dict[str, dict[date, Decimal]],
        day: date,
        currency: str,
    ) -> Decimal:
        """Value of the positions held on *day*, at that day's prices."""

        def get_price(symbol):
            return prices.get(symbol, {}).get(day)

        return self.asset_manager.value_positions(
            self._reconstruct_positions(transactions, day),
            get_price,
            valuation_date=day,
            target_currency=currency,
        )

    # ------------------------------------------------------------------
    # Historical price fetching (delegates to dedicated fetchers)
    # ------------------------------------------------------------------

    def _fetch_missing_prices(
        self,
        known: dict[str, dict[date, Decimal]],
        transactions: list[Transactions],
        start_date: date,
        end_date: date,
    ) -> dict[str, dict[date, Decimal]]:
        """
        *known* extended with the traded symbols it lacks, as symbol -> {day: price},
        read via PriceRepository (DB + fetcher fallback).
        """
        result = dict(known)
        first_day = start_date - timedelta(days=_PRICE_LOOKBACK_DAYS)
        for asset_type, fetcher in (
            ("stocks", self.stock_data_fetcher),
            ("cryptocurrencies", self.crypto_data_fetcher),
        ):
            for symbol in self._symbols_of_type(transactions, asset_type):
                if symbol not in result:
                    history = self.price_repository.get_price_history(
                        symbol, first_day, end_date, fetcher
                    )
                    result[symbol] = _fill_forward(history, first_day, end_date)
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


def refresh_today_snapshot(user, currency: str) -> None:
    """Rebuild today's snapshot; a failure only leaves the stored one in place."""
    today = date.today()
    try:
        PortfolioSnapshotService(currency=currency).build_snapshots_for_user(
            user, today, today, currency=currency
        )
    except Exception:
        logger.exception("Refresh today snapshot failed")


def fill_all_users_to_today(currency: str = "PLN") -> int:
    """
    Bring the snapshots of every user with transactions up to today; return how many
    were written. A failure for one user is logged and does not stop the others.
    """
    service = PortfolioSnapshotService(currency=currency)
    written = 0
    for user in User.objects.filter(transactions__isnull=False).distinct():
        try:
            written += len(service.fill_snapshots_to_today(user))
        except SoftTimeLimitExceeded:
            raise  # the whole task is out of time, not just this user
        except Exception:
            logger.exception("Snapshot fill failed for user %s", user.pk)
    return written
