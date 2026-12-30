"""
Mock implementations of data fetchers for local development and tests.
No external API calls; returns deterministic data based on symbol and date.
Enable via USE_MOCK_DATA_FETCHER=true in environment (see backend.settings).
"""

import random
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pandas as pd

from base.infrastructure.interfaces.economic_calendar import EconomicCalendarFetcher
from base.infrastructure.interfaces.market_data_fetcher import (
    CryptoDataFetcher,
    FXDataFetcher,
    StockDataFetcher,
)
from base.infrastructure.interfaces.news_fetcher import NewsFetcher


def _mock_price_for_symbol(symbol: str) -> Decimal:
    """Deterministic mock price from symbol hash (stable across runs)."""
    n = sum(ord(c) for c in symbol.upper()) % 1000
    return Decimal(str(100 + (n % 200) + (n * 0.01)))


# (symbol, day) -> the last stored (date, close) before that day, or None
LastClose = Callable[[str, date], tuple[date, Decimal] | None]

DEFAULT_VOLATILITY = 0.02


class _RandomWalk:
    """
    Mock prices that continue from the last stored close: each day is the previous
    one moved by at most *volatility*. A day's move depends only on the symbol and
    the date, so repeated or split requests give the same prices.
    """

    def __init__(self, last_close: LastClose | None, volatility: float):
        self._last_close = last_close
        self._volatility = volatility

    def _step(self, price: float, symbol: str, day: date) -> float:
        rng = random.Random(f"{symbol.upper()}:{day.isoformat()}")
        return round(price * (1 + rng.uniform(-self._volatility, self._volatility)), 2)

    def series(
        self, symbol: str, base_symbol: str, start_date: date, end_date: date, freq: str
    ) -> pd.Series:
        anchor = self._last_close(symbol, start_date) if self._last_close else None
        if anchor:
            first_day, price = anchor[0] + timedelta(days=1), float(anchor[1])
        else:
            first_day, price = start_date, float(_mock_price_for_symbol(base_symbol))
        values = {}
        for index, day in enumerate(pd.date_range(first_day, end_date, freq=freq).date):
            # Without an anchor the first day is the base price itself
            if anchor or index:
                price = self._step(price, base_symbol, day)
            if day >= start_date:
                values[day] = price
        return pd.Series(values, dtype=float)

    def current(self, symbol: str, base_symbol: str, freq: str) -> Decimal:
        today = date.today()
        anchor = self._last_close(symbol, today) if self._last_close else None
        if not anchor:
            return _mock_price_for_symbol(base_symbol)
        price = float(anchor[1])
        for day in pd.date_range(anchor[0] + timedelta(days=1), today, freq=freq).date:
            price = self._step(price, base_symbol, day)
        return Decimal(str(price))


def _mock_fx_rate(from_currency: str, to_currency: str) -> Decimal:
    """Deterministic mock FX rate: amount_in_from * rate = amount_in_to."""
    if from_currency.upper() == to_currency.upper():
        return Decimal("1")
    n = sum(ord(c) for c in (from_currency + to_currency).upper()) % 100
    # Stable rate in [0.2, 5.0] so conversions look plausible
    rate = 0.2 + (n % 48) * 0.1
    return Decimal(str(round(rate, 4)))


class MockStockDataFetcher(StockDataFetcher):
    """
    Stock data fetcher that returns mock data. No network calls.
    Use for local development or tests when external API is unavailable.
    """

    def __init__(
        self,
        last_close: LastClose | None = None,
        volatility: float = DEFAULT_VOLATILITY,
    ):
        self._walk = _RandomWalk(last_close, volatility)

    def get_current_price(self, symbol: str) -> Decimal | None:
        return self._walk.current(symbol, symbol, "B")

    def get_stock_info(self, symbol: str) -> dict[str, Any] | None:
        price = self.get_current_price(symbol)
        return {
            "symbol": symbol,
            "name": f"{symbol} Inc.",
            "current_price": price,
            "currency": "USD",
            "market_cap": 1_000_000_000,
            "sector": "Technology",
            "industry": "Software",
        }

    def get_currency(self, symbol: str) -> str | None:
        return "USD"

    def get_historical_prices(
        self,
        symbols: list[str],
        start_date: date,
        end_date: date,
    ) -> dict[str, pd.Series]:
        result: dict[str, pd.Series] = {}
        for sym in symbols:
            result[sym] = self._walk.series(sym, sym, start_date, end_date, "B")
        return result

    # ---- Used by get_stock_data / stock_data_service (basic_info, fundamental_analysis, technical_indicators) ----

    def get_basic_stock_info(self, ticker: str) -> dict:
        price = float(_mock_price_for_symbol(ticker))
        return {
            "Company Name": f"{ticker} Inc.",
            "Current Price": price,
            "Price Change": round(random.uniform(-10.0, 10.0), 2),
            "Percent Change": round(random.uniform(-5.0, 5.0), 2),
        }

    def get_fundamental_analysis(self, ticker: str) -> dict:
        price = float(_mock_price_for_symbol(ticker))
        return {
            "Ticker": ticker,
            "Current Price": price,
            "Market Cap": 500_000_000,
            "P/S Ratio": 5.2,
            "P/E Ratio": 22.0,
            "EPS": 4.5,
            "Dividend Yield": 0.5,
            "52 Week High": price * 1.2,
            "52 Week Low": price * 0.85,
            "Dividend History": {"2024": 2.0, "2023": 1.8},
            "Revenue History": {"2024": 100.0, "2023": 90.0},
        }

    def get_technical_indicators(self, ticker: str) -> dict:
        price = float(_mock_price_for_symbol(ticker))
        return {
            "Ticker": ticker,
            "Current Price": price,
            "Volume": 25_000_000,
            "SMA_50": price * 0.98,
            "SMA_200": price * 0.95,
            "RSI": 55.0,
            "MACD": 0.5,
            "MACD_Signal": 0.4,
            "Bollinger_High": price * 1.02,
            "Bollinger_Low": price * 0.98,
        }


class MockCryptoDataFetcher(CryptoDataFetcher):
    """
    Crypto data fetcher that returns mock data. No network calls.
    Use for local development or tests when external API is unavailable.
    """

    def __init__(
        self,
        last_close: LastClose | None = None,
        volatility: float = DEFAULT_VOLATILITY,
    ):
        self._walk = _RandomWalk(last_close, volatility)

    def get_current_price(self, symbol: str) -> Decimal | None:
        # Normalize BTC, ETH etc. to consistent mock price
        base = symbol.split("-")[0] if "-" in symbol else symbol
        # Crypto trades every day, weekends included
        return self._walk.current(symbol, base, "D")

    def get_currency(self, symbol: str) -> str | None:
        if "-" in symbol:
            return symbol.split("-")[-1].upper()
        return "USD"

    def get_historical_prices(
        self,
        symbols: list[str],
        start_date: date,
        end_date: date,
    ) -> dict[str, pd.Series]:
        result: dict[str, pd.Series] = {}
        for sym in symbols:
            base = sym.split("-")[0] if "-" in sym else sym
            # Return keyed by original symbol so callers (e.g. PriceRepository) get expected key
            result[sym] = self._walk.series(sym, base, start_date, end_date, "D")
        return result


class MockFXDataFetcher(FXDataFetcher):
    """
    FX data fetcher that returns mock exchange rates. No network calls.
    Use for local development or tests when external API is unavailable.
    """

    def get_historical_fx_series(
        self,
        from_currency: str,
        to_currency: str,
        start_date: date,
        end_date: date,
    ) -> pd.Series | None:
        rate = float(_mock_fx_rate(from_currency, to_currency))
        dates = pd.date_range(start=start_date, end=end_date, freq="B")
        values = [rate] * len(dates)
        return pd.Series(values, index=pd.DatetimeIndex(dates))

    def get_current_rate(self, from_currency: str, to_currency: str) -> Decimal | None:
        return _mock_fx_rate(from_currency, to_currency)


def _seed_from_text(text: str) -> int:
    """Deterministic integer seed from a string (stable across runs)."""
    return sum(ord(c) for c in (text or "").upper()) % (2**32)


class MockNewsFetcher(NewsFetcher):
    """
    News fetcher that returns deterministic mock articles. No network calls.
    Use for local development / demo when external news APIs are unavailable.
    """

    _HEADLINES = [
        "{q} posts quarterly update",
        "Analysts weigh in on {q} outlook",
        "{q} announces strategic partnership",
        "What {q} investors should watch this week",
        "{q} shares move on sector news",
        "{q} expands into new markets",
        "Earnings preview: {q} in focus",
        "{q} unveils product roadmap",
    ]

    def get_news(self, query: str, count: int = 5) -> list[dict]:
        query = (query or "MARKET").strip() or "MARKET"
        rng = random.Random(_seed_from_text(query))
        headlines = self._HEADLINES[:]
        rng.shuffle(headlines)
        news: list[dict] = []
        for i in range(max(0, count)):
            headline = headlines[i % len(headlines)].format(q=query.upper())
            news.append(
                {
                    "title": headline,
                    "link": f"https://example.com/news/{query.upper()}/{i}",
                    "summary": (
                        f"{query.upper()} — {headline}. This is sample demo content "
                        f"generated offline for development; no live data is used."
                    ),
                }
            )
        return news


class MockEconomicCalendarFetcher(EconomicCalendarFetcher):
    """
    Economic calendar fetcher returning deterministic mock earnings/IPO events.
    No network calls. Dates are spread around today so events show in the demo calendar.
    """

    # (symbol, name) roster used for both earnings and IPO mock events.
    _ROSTER = [
        ("AAPL", "Apple Inc."),
        ("MSFT", "Microsoft Corporation"),
        ("GOOGL", "Alphabet Inc."),
        ("AMZN", "Amazon.com Inc."),
        ("NVDA", "NVIDIA Corporation"),
        ("META", "Meta Platforms Inc."),
        ("TSLA", "Tesla Inc."),
        ("NFLX", "Netflix Inc."),
        ("AMD", "Advanced Micro Devices Inc."),
        ("INTC", "Intel Corporation"),
    ]

    def get_earnings(self) -> list:
        """Return 6-column rows: [symbol, name, reportDate, fiscalDateEnding, estimate, currency]."""
        today = date.today()
        rows: list[list] = []
        for i, (symbol, name) in enumerate(self._ROSTER):
            rng = random.Random(_seed_from_text(symbol) + today.toordinal())
            report = today + timedelta(days=(i * 3) - 14)  # spread -14..+13 days
            fiscal = report - timedelta(days=30)
            estimate = round(rng.uniform(0.2, 4.5), 2)
            rows.append(
                [
                    symbol,
                    name,
                    report.strftime("%Y-%m-%d"),
                    fiscal.strftime("%Y-%m-%d"),
                    str(estimate),
                    "USD",
                ]
            )
        return rows

    def get_ipo(self) -> list:
        """Return 7-column rows: [symbol, name, ipoDate, priceRangeLow, priceRangeHigh, currency, exchange]."""
        today = date.today()
        rows: list[list] = []
        for i, (symbol, name) in enumerate(self._ROSTER):
            rng = random.Random(_seed_from_text(symbol) + today.toordinal() + 7)
            ipo_date = today + timedelta(days=(i * 4) - 10)  # spread -10..+26 days
            low = round(rng.uniform(8.0, 30.0), 2)
            high = round(low + rng.uniform(2.0, 10.0), 2)
            rows.append(
                [
                    f"{symbol}-IPO",
                    name,
                    ipo_date.strftime("%Y-%m-%d"),
                    str(low),
                    str(high),
                    "USD",
                    "NASDAQ",
                ]
            )
        return rows
