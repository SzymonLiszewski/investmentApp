"""
Service for building and managing daily portfolio value snapshots.

Snapshots are calculated by reconstructing positions from transactions,
fetching historical prices via ``PriceRepository`` (which uses data fetchers
internally and persists to DB), and valuing the positions via ``AssetManager.value_positions``.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from celery.exceptions import SoftTimeLimitExceeded
from django.contrib.auth.models import User
from django.db import transaction

from base.infrastructure.db import PriceRepository
from base.infrastructure.interfaces.market_data_fetcher import CryptoDataFetcher, StockDataFetcher
from base.services import get_default_crypto_fetcher, get_default_stock_fetcher
from portfolio.models import PortfolioSnapshot, Transactions
from portfolio.selectors import get_days_without_snapshot
from portfolio.utils import days_between, fill_forward

from .asset_manager import AssetManager
from .currency_converter import MissingFxRateError

logger = logging.getLogger(__name__)

# Prices are read from this many days before the first snapshot, so a range that
# starts on a weekend or holiday still has an earlier close to use.
_PRICE_LOOKBACK_DAYS = 10

DEFAULT_CURRENCY = "PLN"

# Quotes of one symbol, or rates of one currency, for each day they are known
DailyQuotes = dict[date, Decimal]


@dataclass
class _MarketData:
    """Everything needed to value a portfolio on past days."""

    prices: dict[str, DailyQuotes] = field(default_factory=dict)
    rates: dict[str, DailyQuotes] = field(default_factory=dict)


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

        Existing snapshots in the range are overwritten. Days that cannot be valued
        because an exchange rate is missing are left without a snapshot.
        Returns the list of created/updated ``PortfolioSnapshot`` instances.

        Rebuilds of one user run one at a time and read the transactions only once
        it is their turn, so an older rebuild cannot overwrite newer results.
        """
        currency = currency or self.currency
        end_date = min(end_date, date.today())

        # Prices are shared between users: fetch them before the transaction, so that
        # two users' rebuilds don't hold price rows the other one is waiting for.
        market = _MarketData()
        self._load_missing(
            market, self._transactions_until(user, end_date), start_date, end_date, currency
        )
        with transaction.atomic():
            self._wait_for_turn(user)
            transactions = self._transactions_until(user, end_date)
            if not transactions:
                return []
            # Usually nothing: only assets added since the first read
            self._load_missing(market, transactions, start_date, end_date, currency)
            snapshots = self._daily_snapshots(
                user, transactions, market, start_date, end_date, currency
            )
            days = {snapshot.date for snapshot in snapshots}
            missing = [day for day in days_between(start_date, end_date) if day not in days]
            if missing:
                logger.warning(
                    "No %s snapshots for user %s on %d day(s), first %s: missing exchange rate",
                    currency,
                    user.pk,
                    len(missing),
                    missing[0],
                )
                PortfolioSnapshot.objects.filter(
                    user=user, currency=currency, date__in=missing
                ).delete()
            return PortfolioSnapshot.objects.bulk_create(
                snapshots,
                update_conflicts=True,
                unique_fields=["user", "date", "currency"],
                update_fields=["total_value", "total_invested"],
            )

    def rebuild_from(self, user: User, start_date: date) -> list[PortfolioSnapshot]:
        """
        Rebuild the history after a transaction dated *start_date* was added.

        Snapshots in the other currencies are only removed; they are added again when
        the user views that currency. If the rebuild fails, the days stay missing
        instead of outdated, and the next fill adds them.
        """
        with transaction.atomic():
            self._wait_for_turn(user)
            PortfolioSnapshot.objects.filter(user=user, date__gte=start_date).delete()
        return self.build_snapshots_for_user(user, start_date, date.today())

    @staticmethod
    def _wait_for_turn(user: User) -> None:
        """Lock the user until the end of the transaction, so rebuilds don't overlap."""
        # no_key: a plain FOR UPDATE would also block saving new transactions, which
        # reference the user row
        User.objects.select_for_update(no_key=True).get(pk=user.pk)

    def fill_snapshots_to_today(self, user: User) -> list[PortfolioSnapshot]:
        """
        Add the days without a snapshot, starting from the first one. The day before
        it is rebuilt too, as it may have been saved before that day ended.
        """
        missing = get_days_without_snapshot(user, self.currency)
        if not missing:
            return []
        first_day = user.transactions.order_by("date").values_list("date", flat=True).first()
        start_date = max(first_day, missing[0] - timedelta(days=1))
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
        market: _MarketData,
        start_date: date,
        end_date: date,
        currency: str,
    ) -> list[PortfolioSnapshot]:
        """Unsaved snapshots for the days of the range that can be valued."""
        # Running total of net cash invested (BUY adds, SELL subtracts)
        total_invested = Decimal("0")
        tx_index = 0

        snapshots: list[PortfolioSnapshot] = []
        for day in days_between(start_date, end_date):
            try:
                # Include any transactions on or before this day in total_invested.
                # One without a rate is tried again on each later day, so it leaves
                # out all of them: their total would be wrong without it.
                while tx_index < len(transactions) and transactions[tx_index].date <= day:
                    total_invested += self._cash_flow(transactions[tx_index], market, currency)
                    tx_index += 1
                total_value = self._value_on(transactions, market, day, currency)
            except MissingFxRateError:
                continue
            snapshots.append(
                PortfolioSnapshot(
                    user=user,
                    date=day,
                    currency=currency,
                    total_value=total_value,
                    total_invested=total_invested,
                )
            )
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

    def _transaction_currency(self, tx: Transactions) -> str:
        return tx.currency or self.asset_manager._get_native_currency(tx.product)

    def _cash_flow(self, tx: Transactions, market: _MarketData, currency: str) -> Decimal:
        """
        Money a transaction put in (BUY) or took out (SELL), in *currency* at the
        rate of its day.
        """
        amount = tx.price * tx.quantity
        from_currency = self._transaction_currency(tx)
        if amount and from_currency != currency:
            rate = market.rates.get(from_currency, {}).get(tx.date)
            if rate is None:
                raise MissingFxRateError(f"No {from_currency}/{currency} rate on {tx.date}")
            amount *= rate
        return amount if tx.transactionType == Transactions.transaction_type.BUY else -amount

    def _value_on(
        self,
        transactions: list,
        market: _MarketData,
        day: date,
        currency: str,
    ) -> Decimal:
        """Value of the positions held on *day*, at that day's prices and rates."""

        def get_price(symbol):
            return market.prices.get(symbol, {}).get(day)

        def convert(amount, from_currency, _to_currency):
            rate = market.rates.get(from_currency, {}).get(day)
            return amount * rate if rate is not None else None

        return self.asset_manager.value_positions(
            self._reconstruct_positions(transactions, day),
            get_price,
            valuation_date=day,
            target_currency=currency,
            convert=convert,
        )

    # ------------------------------------------------------------------
    # Historical prices and exchange rates (delegates to dedicated fetchers)
    # ------------------------------------------------------------------

    def _load_missing(
        self,
        market: _MarketData,
        transactions: list[Transactions],
        start_date: date,
        end_date: date,
        currency: str,
    ) -> None:
        """Add to *market* the prices and rates the transactions need and it lacks."""
        if not transactions:
            return
        first_day = start_date - timedelta(days=_PRICE_LOOKBACK_DAYS)
        for asset_type, fetcher in (
            ("stocks", self.stock_data_fetcher),
            ("cryptocurrencies", self.crypto_data_fetcher),
        ):
            for symbol in self._symbols_of_type(transactions, asset_type):
                if symbol not in market.prices:
                    history = self.price_repository.get_price_history(
                        symbol, first_day, end_date, fetcher
                    )
                    market.prices[symbol] = fill_forward(history, first_day, end_date)

        currencies = {self._transaction_currency(tx) for tx in transactions}
        currencies |= {self.asset_manager._get_native_currency(tx.product) for tx in transactions}
        for from_currency in sorted(currencies - {currency} - market.rates.keys()):
            # From the first transaction: each one is converted at the rate of its day
            market.rates[from_currency] = self.asset_manager.currency_converter.get_daily_rates(
                from_currency, currency, min(start_date, transactions[0].date), end_date
            )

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


def fill_all_users_to_today() -> int:
    """
    Bring the snapshots of every user with transactions up to today, in PLN and in the
    other currencies they have viewed; return how many were written. A failure is
    logged and does not stop the others.
    """
    services: dict[str, PortfolioSnapshotService] = {}
    written = 0
    for user in User.objects.filter(transactions__isnull=False).distinct():
        viewed = user.portfolio_snapshots.order_by().values_list("currency", flat=True).distinct()
        for currency in sorted({DEFAULT_CURRENCY, *viewed}):
            # One service per currency for all users: it remembers exchange rates
            if currency not in services:
                services[currency] = PortfolioSnapshotService(currency=currency)
            try:
                written += len(services[currency].fill_snapshots_to_today(user))
            except SoftTimeLimitExceeded:
                raise  # the whole task is out of time, not just this user
            except Exception:
                logger.exception("%s snapshot fill failed for user %s", currency, user.pk)
    return written
