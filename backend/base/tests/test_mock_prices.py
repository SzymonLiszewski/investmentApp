"""Tests for the random-walk mock price fetchers."""

from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings

from base.infrastructure.db import PriceRepository
from base.infrastructure.providers.mock_fetchers import (
    MockCryptoDataFetcher,
    MockStockDataFetcher,
)
from base.services import get_default_stock_fetcher

MONDAY = date(2026, 12, 14)


class MockPriceWalkTests(TestCase):
    def setUp(self):
        self.repo = PriceRepository()
        self.fetcher = MockStockDataFetcher(self.repo.get_last_close_before)

    def fetch_day_by_day(self, fetcher, days):
        return [
            self.repo.get_price_history("AAPL", day, day, fetcher)[day]
            for day in (MONDAY + timedelta(days=n) for n in range(days))
        ]

    def test_daily_fetches_move_the_price_and_continue_the_walk(self):
        self.repo.save_prices(
            "AAPL", [{"date": MONDAY - timedelta(days=3), "close": Decimal("500")}]
        )

        prices = self.fetch_day_by_day(self.fetcher, 5)

        self.assertEqual(len(set(prices)), 5)
        previous = Decimal("500")
        for price in prices:
            self.assertLessEqual(abs(price - previous), previous * Decimal("0.0201"))
            previous = price

    def test_one_range_gives_the_same_prices_as_single_days(self):
        friday = MONDAY + timedelta(days=4)
        in_one_go = self.fetcher.get_historical_prices(["AAPL"], MONDAY, friday)["AAPL"]

        one_by_one = self.fetch_day_by_day(self.fetcher, 5)

        self.assertEqual([Decimal(str(v)) for v in in_one_go], one_by_one)

    def test_current_price_matches_the_history_of_today(self):
        today = date.today()
        self.repo.save_prices(
            "BTC", [{"date": today - timedelta(days=2), "close": Decimal("1000")}]
        )
        fetcher = MockCryptoDataFetcher(self.repo.get_last_close_before)

        history = fetcher.get_historical_prices(["BTC"], today, today)["BTC"]

        self.assertEqual(fetcher.get_current_price("BTC"), Decimal(str(history[today])))
        self.assertNotEqual(fetcher.get_current_price("BTC"), Decimal("1000"))

    @override_settings(USE_MOCK_DATA_FETCHER=True, MOCK_PRICE_VOLATILITY=0)
    def test_zero_volatility_keeps_the_price_constant(self):
        fetcher = get_default_stock_fetcher()

        prices = self.fetch_day_by_day(fetcher, 5)

        self.assertEqual(set(prices), {Decimal("188.86")})
        self.assertEqual(fetcher.get_current_price("AAPL"), Decimal("188.86"))
