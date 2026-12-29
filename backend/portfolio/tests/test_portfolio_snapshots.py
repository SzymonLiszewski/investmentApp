"""
Unit tests for PortfolioSnapshotService.
"""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import Mock, patch

import pandas as pd
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from base.infrastructure.interfaces.market_data_fetcher import (
    CryptoDataFetcher,
    FXDataFetcher,
    StockDataFetcher,
)
from base.models import Asset, PriceHistory
from portfolio.models import PortfolioSnapshot, Transactions
from portfolio.services.asset_manager import AssetManager
from portfolio.services.currency_converter import CurrencyConverter
from portfolio.services.portfolio_snapshots import PortfolioSnapshotService


def _make_price_series(dates, prices):
    """Helper — build a pd.Series indexed by ``datetime.date``."""
    return pd.Series(prices, index=dates)


class PortfolioSnapshotServiceTests(TestCase):
    """Tests for building portfolio value snapshots."""

    def setUp(self):
        self.user = User.objects.create_user("testuser", "test@test.com", "pass")
        self.stock = Asset.objects.create(
            symbol="AAPL",
            name="Apple Inc.",
            asset_type="stocks",
        )
        self.bond = Asset.objects.create(
            name="Bond EDO1234",
            asset_type="bonds",
            bond_type="EDO",
            face_value=Decimal("100.00"),
            maturity_date=date(2030, 1, 1),
        )

        # Inject mock fetchers for both stocks and crypto
        self.mock_stock_fetcher = Mock(spec=StockDataFetcher)
        self.mock_crypto_fetcher = Mock(spec=CryptoDataFetcher)

        # Default: return empty so tests that don't need prices work
        self.mock_stock_fetcher.get_historical_prices.return_value = {}
        self.mock_crypto_fetcher.get_historical_prices.return_value = {}

        self.service = PortfolioSnapshotService(
            currency="USD",
            stock_data_fetcher=self.mock_stock_fetcher,
            crypto_data_fetcher=self.mock_crypto_fetcher,
        )

    # ------------------------------------------------------------------
    # Stock tests
    # ------------------------------------------------------------------

    def test_build_snapshots_single_stock(self):
        """BUY 10 AAPL — snapshots should equal price × qty each day."""
        Transactions.objects.create(
            owner=self.user,
            product=self.stock,
            transactionType="B",
            quantity=10,
            price=150.0,
            date=date(2026, 1, 1),
        )

        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series(
                [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)],
                [150.0, 155.0, 152.0],
            ),
        }

        snapshots = self.service.build_snapshots_for_user(
            self.user,
            date(2026, 1, 1),
            date(2026, 1, 3),
            currency="USD",
        )

        self.assertEqual(len(snapshots), 3)
        self.assertAlmostEqual(float(snapshots[0].total_value), 1500.0, places=2)
        self.assertAlmostEqual(float(snapshots[1].total_value), 1550.0, places=2)
        self.assertAlmostEqual(float(snapshots[2].total_value), 1520.0, places=2)

        # Verify stock fetcher was called with stock symbols only
        call_args = self.mock_stock_fetcher.get_historical_prices.call_args
        self.assertEqual(call_args[0][0], ["AAPL"])

    def test_build_snapshots_buy_and_sell(self):
        """BUY 10 on Jan 1, SELL 5 on Jan 2 → quantity at Jan 3 = 5."""
        Transactions.objects.create(
            owner=self.user,
            product=self.stock,
            transactionType="B",
            quantity=10,
            price=150.0,
            date=date(2026, 1, 1),
        )
        Transactions.objects.create(
            owner=self.user,
            product=self.stock,
            transactionType="S",
            quantity=5,
            price=155.0,
            date=date(2026, 1, 2),
        )

        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series(
                [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)],
                [150.0, 155.0, 160.0],
            ),
        }

        snapshots = self.service.build_snapshots_for_user(
            self.user,
            date(2026, 1, 1),
            date(2026, 1, 3),
            currency="USD",
        )

        self.assertEqual(len(snapshots), 3)
        self.assertAlmostEqual(float(snapshots[0].total_value), 1500.0, places=2)
        self.assertAlmostEqual(float(snapshots[1].total_value), 775.0, places=2)
        self.assertAlmostEqual(float(snapshots[2].total_value), 800.0, places=2)

    # ------------------------------------------------------------------
    # Bond tests
    # ------------------------------------------------------------------

    def test_build_snapshots_with_bond(self):
        """Bond valued via BondCalculator with interest accrual (no conversion needed)."""
        Transactions.objects.create(
            owner=self.user,
            product=self.bond,
            transactionType="B",
            quantity=5,
            price=100.0,
            date=date(2026, 1, 1),
        )

        snapshots = self.service.build_snapshots_for_user(
            self.user,
            date(2026, 1, 1),
            date(2026, 1, 2),
            currency="PLN",
        )

        self.assertEqual(len(snapshots), 2)
        # Day 0 (purchase day): purchase_date == valuation_date → face_value × qty
        self.assertAlmostEqual(float(snapshots[0].total_value), 500.0, places=2)
        # Day 1: interest starts accruing → value >= face_value × qty
        self.assertGreaterEqual(float(snapshots[1].total_value), 500.0)

    # ------------------------------------------------------------------
    # Crypto tests
    # ------------------------------------------------------------------

    def test_crypto_uses_crypto_fetcher(self):
        """Crypto symbols are sent to crypto_data_fetcher, not stock_data_fetcher."""
        crypto = Asset.objects.create(
            symbol="BTC",
            name="Bitcoin",
            asset_type="cryptocurrencies",
        )
        Transactions.objects.create(
            owner=self.user,
            product=crypto,
            transactionType="B",
            quantity=1,
            price=50000.0,
            date=date(2026, 1, 1),
        )

        # Crypto fetcher receives DB-format symbol ('BTC'), returns keyed by 'BTC'
        self.mock_crypto_fetcher.get_historical_prices.return_value = {
            "BTC": _make_price_series([date(2026, 1, 1)], [50000.0]),
        }

        snapshots = self.service.build_snapshots_for_user(
            self.user,
            date(2026, 1, 1),
            date(2026, 1, 1),
            currency="USD",
        )

        # Verify crypto fetcher was called with DB-format symbol
        crypto_call = self.mock_crypto_fetcher.get_historical_prices.call_args
        self.assertEqual(crypto_call[0][0], ["BTC"])

        # Verify stock fetcher was NOT called with crypto symbols
        stock_call = self.mock_stock_fetcher.get_historical_prices.call_args
        # stock_data_fetcher should not be called at all (no stocks)
        self.assertIsNone(stock_call)

        self.assertEqual(len(snapshots), 1)
        self.assertAlmostEqual(float(snapshots[0].total_value), 50000.0, places=2)

    def test_mixed_stock_and_crypto(self):
        """Stocks go to stock_fetcher, crypto goes to crypto_fetcher."""
        crypto = Asset.objects.create(
            symbol="ETH",
            name="Ethereum",
            asset_type="cryptocurrencies",
        )
        Transactions.objects.create(
            owner=self.user,
            product=self.stock,
            transactionType="B",
            quantity=10,
            price=150.0,
            date=date(2026, 1, 1),
        )
        Transactions.objects.create(
            owner=self.user,
            product=crypto,
            transactionType="B",
            quantity=2,
            price=3000.0,
            date=date(2026, 1, 1),
        )

        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series([date(2026, 1, 1)], [150.0]),
        }
        self.mock_crypto_fetcher.get_historical_prices.return_value = {
            "ETH": _make_price_series([date(2026, 1, 1)], [3000.0]),
        }

        snapshots = self.service.build_snapshots_for_user(
            self.user,
            date(2026, 1, 1),
            date(2026, 1, 1),
            currency="USD",
        )

        # Stock fetcher called with ['AAPL']
        stock_call = self.mock_stock_fetcher.get_historical_prices.call_args
        self.assertEqual(stock_call[0][0], ["AAPL"])

        # Crypto fetcher called with ['ETH']
        crypto_call = self.mock_crypto_fetcher.get_historical_prices.call_args
        self.assertEqual(crypto_call[0][0], ["ETH"])

        # Total = 10×150 + 2×3000 = 7500
        self.assertEqual(len(snapshots), 1)
        self.assertAlmostEqual(float(snapshots[0].total_value), 7500.0, places=2)

    # ------------------------------------------------------------------
    # General tests
    # ------------------------------------------------------------------

    def test_build_snapshots_no_transactions(self):
        """User with no transactions → empty list."""
        other_user = User.objects.create_user("other", "other@test.com", "pass")

        snapshots = self.service.build_snapshots_for_user(
            other_user,
            date(2026, 1, 1),
            date(2026, 1, 3),
        )

        self.assertEqual(len(snapshots), 0)

    def test_snapshots_update_or_create(self):
        """Running twice overwrites existing snapshots (no duplicates)."""
        Transactions.objects.create(
            owner=self.user,
            product=self.stock,
            transactionType="B",
            quantity=10,
            price=150.0,
            date=date(2026, 1, 1),
        )

        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series([date(2026, 1, 1)], [150.0]),
        }

        self.service.build_snapshots_for_user(
            self.user,
            date(2026, 1, 1),
            date(2026, 1, 1),
            currency="USD",
        )

        # Change price and rebuild. Clear cached prices so repository refetches
        # and uses the new mock value (otherwise DB would still have 150).
        PriceHistory.objects.filter(symbol="AAPL", date=date(2026, 1, 1)).delete()
        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series([date(2026, 1, 1)], [200.0]),
        }

        self.service.build_snapshots_for_user(
            self.user,
            date(2026, 1, 1),
            date(2026, 1, 1),
            currency="USD",
        )

        count = PortfolioSnapshot.objects.filter(
            user=self.user,
            date=date(2026, 1, 1),
            currency="USD",
        ).count()
        self.assertEqual(count, 1)

        snap = PortfolioSnapshot.objects.get(
            user=self.user,
            date=date(2026, 1, 1),
            currency="USD",
        )
        self.assertAlmostEqual(float(snap.total_value), 2000.0, places=2)

    def test_weekend_forward_fill(self):
        """When no price on a date, the last known price is used."""
        Transactions.objects.create(
            owner=self.user,
            product=self.stock,
            transactionType="B",
            quantity=10,
            price=150.0,
            date=date(2026, 1, 2),  # Friday
        )

        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series([date(2026, 1, 2)], [150.0]),
        }

        snapshots = self.service.build_snapshots_for_user(
            self.user,
            date(2026, 1, 2),
            date(2026, 1, 4),  # Sun
            currency="USD",
        )

        self.assertEqual(len(snapshots), 3)
        for snap in snapshots:
            self.assertAlmostEqual(float(snap.total_value), 1500.0, places=2)

    def _buy_stock(self, day):
        Transactions.objects.create(
            owner=self.user,
            product=self.stock,
            transactionType="B",
            quantity=10,
            price=150.0,
            date=day,
        )

    def test_range_starting_on_weekend_uses_friday_price(self):
        self._buy_stock(date(2026, 1, 2))
        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series([date(2026, 1, 2)], [150.0]),
        }

        snapshots = self.service.build_snapshots_for_user(
            self.user, date(2026, 1, 4), date(2026, 1, 4)
        )

        self.assertEqual([snap.total_value for snap in snapshots], [Decimal("1500")])

    def test_days_before_first_known_price_are_valued_at_zero(self):
        self._buy_stock(date(2026, 1, 1))
        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series([date(2026, 1, 3)], [150.0]),
        }

        snapshots = self.service.build_snapshots_for_user(
            self.user, date(2026, 1, 1), date(2026, 1, 3)
        )

        self.assertEqual([snap.total_value for snap in snapshots], [0, 0, Decimal("1500")])

    def test_number_of_queries_does_not_grow_with_days(self):
        self._buy_stock(date(2025, 1, 1))

        def count_queries(end):
            with CaptureQueriesContext(connection) as queries:
                self.service.build_snapshots_for_user(self.user, date(2025, 1, 1), end)
            return len(queries)

        self.assertEqual(count_queries(date(2025, 1, 2)), count_queries(date(2025, 3, 1)))

    def test_asset_added_while_waiting_for_the_lock_is_priced(self):
        """Transactions are read again under the lock, with prices for new assets."""
        self._buy_stock(date(2026, 1, 1))
        self.mock_stock_fetcher.get_historical_prices.return_value = {
            "AAPL": _make_price_series([date(2026, 1, 1)], [150.0]),
        }
        current = self.service._transactions_until(self.user, date(2026, 1, 1))

        with patch.object(self.service, "_transactions_until", side_effect=[[], current]):
            snapshots = self.service.build_snapshots_for_user(
                self.user, date(2026, 1, 1), date(2026, 1, 1)
            )

        self.assertEqual(snapshots[0].total_value, Decimal("1500"))


class PortfolioSnapshotCurrencyConversionTests(TestCase):
    """Snapshots are converted at the exchange rate of their day."""

    # Thursday to Saturday
    DAYS = (date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3))

    def setUp(self):
        self.user = User.objects.create_user("testuser", "test@test.com", "pass")
        self.stock_us = Asset.objects.create(symbol="AAPL", name="Apple", asset_type="stocks")
        self.stock_wa = Asset.objects.create(symbol="CDR.WA", name="CDR", asset_type="stocks")
        self.bond = Asset.objects.create(
            name="Bond EDO1234",
            asset_type="bonds",
            bond_type="EDO",
            face_value=Decimal("100.00"),
            maturity_date=date(2030, 1, 1),
        )
        self.stock_fetcher = Mock(spec=StockDataFetcher)
        self.stock_fetcher.get_historical_prices.side_effect = lambda symbols, *_: {
            symbols[0]: _make_price_series([self.DAYS[0]], [150.0])
        }
        self.fx_fetcher = Mock(spec=FXDataFetcher)

    def _service(self, currency, rates):
        """Service with the given {(from, to): {day: rate}} quotes."""

        def get_series(from_currency, to_currency, start, end):
            quotes = rates.get((from_currency, to_currency), {})
            quotes = {day: rate for day, rate in quotes.items() if start <= day <= end}
            if not quotes:
                return None
            return pd.Series(quotes.values(), index=pd.DatetimeIndex(quotes.keys()))

        self.fx_fetcher.get_historical_fx_series.side_effect = get_series
        asset_manager = AssetManager(default_currency=currency)
        asset_manager.currency_converter = CurrencyConverter(self.fx_fetcher)
        return PortfolioSnapshotService(
            currency=currency,
            stock_data_fetcher=self.stock_fetcher,
            crypto_data_fetcher=Mock(spec=CryptoDataFetcher),
            asset_manager=asset_manager,
        )

    def _buy(self, asset, day=DAYS[0], quantity=10, price=100, currency=None):
        Transactions.objects.create(
            owner=self.user,
            product=asset,
            quantity=quantity,
            price=price,
            date=day,
            currency=currency,
        )

    def _build(self, service, start=DAYS[0], end=DAYS[2]):
        service.build_snapshots_for_user(self.user, start, end)
        return self._saved(service.currency)

    def _saved(self, currency="PLN"):
        """{day of month: (value, invested)} of the saved snapshots."""
        return {
            snap.date.day: (snap.total_value, snap.total_invested)
            for snap in PortfolioSnapshot.objects.filter(currency=currency)
        }

    def test_value_uses_rate_of_the_day_and_invested_that_of_the_transaction(self):
        self._buy(self.stock_us)
        rates = {("USD", "PLN"): dict(zip(self.DAYS, (4.0, 5.0, 6.0), strict=True))}

        self.assertEqual(
            self._build(self._service("PLN", rates)),
            {1: (6000, 4000), 2: (7500, 4000), 3: (9000, 4000)},
        )

    def test_same_currency_needs_no_rates(self):
        self._buy(self.stock_wa)

        self.assertEqual(self._build(self._service("PLN", {}))[1], (1500, 1000))
        self.fx_fetcher.get_historical_fx_series.assert_not_called()

    def test_bond_converted_to_usd(self):
        self._buy(self.bond, quantity=5)
        rates = {("PLN", "USD"): {self.DAYS[0]: 0.25}}

        self.assertEqual(self._build(self._service("USD", rates))[1], (125, 125))

    def test_mixed_portfolio(self):
        for asset in (self.stock_us, self.stock_wa, self.bond):
            self._buy(asset)
        rates = {("USD", "PLN"): {self.DAYS[0]: 4.0}}

        # 1500 USD + 1500 PLN + 1000 PLN
        self.assertEqual(self._build(self._service("PLN", rates))[1], (8500, 6000))

    def test_one_day_without_quote_uses_the_previous_rate(self):
        self._buy(self.stock_us)
        rates = {("USD", "PLN"): {self.DAYS[0]: 4.0, self.DAYS[2]: 6.0}}

        self.assertEqual(self._build(self._service("PLN", rates))[2], (6000, 4000))

    def test_range_starting_on_weekend_uses_friday_rate(self):
        self._buy(self.stock_us, day=self.DAYS[2])
        rates = {("USD", "PLN"): {self.DAYS[1]: 5.0}}

        saved = self._build(self._service("PLN", rates), start=self.DAYS[2])

        self.assertEqual(saved, {3: (7500, 5000)})

    def test_without_any_rates_nothing_wrong_is_saved_and_old_snapshots_go(self):
        self._buy(self.stock_us)
        PortfolioSnapshot.objects.create(user=self.user, date=self.DAYS[1], total_value=1)

        with self.assertLogs("portfolio.services.portfolio_snapshots", "WARNING"):
            saved = self._build(self._service("PLN", {}))

        self.assertEqual(saved, {})

    def test_days_after_a_week_without_rates_are_left_out(self):
        self._buy(self.stock_us)
        rates = {("USD", "PLN"): {self.DAYS[0]: 4.0, date(2026, 1, 12): 5.0}}

        saved = self._build(self._service("PLN", rates), end=date(2026, 1, 13))

        self.assertEqual(sorted(saved), [1, 2, 3, 4, 5, 6, 7, 8, 12, 13])

    def test_transaction_without_rate_leaves_out_all_later_days(self):
        self._buy(self.stock_wa)
        self._buy(self.stock_wa, day=self.DAYS[1], currency="EUR")

        self.assertEqual(self._build(self._service("PLN", {})), {1: (1500, 1000)})

    def test_fill_adds_days_that_had_no_rate_before(self):
        today = date.today()
        self._buy(self.stock_us, day=today - timedelta(days=3))
        self._service("PLN", {}).fill_snapshots_to_today(self.user)
        self.assertEqual(self._saved(), {})
        rates = {("USD", "PLN"): {today - timedelta(days=3): 4.0}}

        self._service("PLN", rates).fill_snapshots_to_today(self.user)

        self.assertEqual(len(self._saved()), 4)

    def test_new_transaction_removes_later_snapshots_in_other_currencies(self):
        today = date.today()
        days = [today - timedelta(days=n) for n in (3, 2, 1)]
        self._buy(self.stock_wa, day=days[0])
        for day in days:
            PortfolioSnapshot.objects.create(
                user=self.user, date=day, currency="USD", total_value=1
            )

        self._service("PLN", {}).rebuild_from(self.user, days[1])

        in_usd = PortfolioSnapshot.objects.filter(currency="USD")
        self.assertEqual([snap.date for snap in in_usd], [days[0]])
        self.assertEqual(PortfolioSnapshot.objects.filter(currency="PLN").count(), 3)
