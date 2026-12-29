"""
Currency converter for converting asset values between currencies.

Uses an FXDataFetcher (default from base.services) for rates; falls back to
yfinance when no fetcher is provided (backward compatibility).
"""

import logging
from datetime import date, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

import pandas as pd
import yfinance as yf

from portfolio.utils import fill_forward

if TYPE_CHECKING:
    from base.infrastructure.interfaces.market_data_fetcher import FXDataFetcher

logger = logging.getLogger(__name__)

# There are no quotes on weekends and holidays, so the last earlier rate is used, but
# not an older one than this: a longer gap means that data is missing.
MAX_RATE_AGE_DAYS = 7


class MissingFxRateError(Exception):
    """There is no exchange rate to convert an amount with."""


def _get_default_fx_fetcher():
    """Lazy import to avoid circular imports."""
    from base.services import get_default_fx_fetcher

    return get_default_fx_fetcher()


class CurrencyConverter:
    """
    Single entry point for FX: spot conversion, exchange rate, and time-series
    conversion. Uses FXDataFetcher when provided (or default); otherwise
    fetches current rate via yfinance.
    """

    def __init__(self, fx_fetcher: Optional["FXDataFetcher"] = None):
        """
        Args:
            fx_fetcher: Optional. When set, used for current rate and historical
                FX series. When None, uses default from base.services for
                get_historical_fx_series/convert_series, and yfinance for
                _fetch_rate (current rate).
        """
        self._cache: dict[str, Decimal] = {}
        # (from, to) -> (first day, last day, rates)
        self._daily_cache: dict[tuple[str, str], tuple[date, date, dict[date, Decimal]]] = {}
        self._fx_fetcher = fx_fetcher

    def _get_fx_fetcher(self) -> Optional["FXDataFetcher"]:
        if self._fx_fetcher is not None:
            return self._fx_fetcher
        return _get_default_fx_fetcher()

    def convert(
        self,
        amount: Decimal,
        from_currency: str,
        to_currency: str,
    ) -> Decimal | None:
        """
        Convert *amount* from one currency to another.

        Args:
            amount: Amount to convert.
            from_currency: Source currency code (e.g. ``'USD'``).
            to_currency: Target currency code (e.g. ``'PLN'``).

        Returns:
            Converted amount or ``None`` if conversion fails.
        """
        if from_currency == to_currency:
            return amount

        rate = self._get_cached_rate(from_currency, to_currency)
        if rate is None:
            return None

        return amount * rate

    def get_exchange_rate(
        self,
        from_currency: str,
        to_currency: str,
    ) -> Decimal | None:
        """
        Get the exchange rate between two currencies.

        Returns:
            Exchange rate as ``Decimal`` or ``None`` if not available.
        """
        if from_currency == to_currency:
            return Decimal("1.0")

        return self._get_cached_rate(from_currency, to_currency)

    def clear_cache(self):
        """Clear the exchange rate cache."""
        self._cache.clear()
        self._daily_cache.clear()

    def _get_cached_rate(
        self,
        from_currency: str,
        to_currency: str,
    ) -> Decimal | None:
        """Return cached rate or fetch and cache it."""
        cache_key = f"{from_currency}_{to_currency}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        rate = self._fetch_rate(from_currency, to_currency)
        if rate is not None:
            self._cache[cache_key] = rate
        return rate

    def _fetch_rate(
        self,
        from_currency: str,
        to_currency: str,
    ) -> Decimal | None:
        """Fetch the current exchange rate (via fetcher when set, else yfinance)."""
        fetcher = self._get_fx_fetcher()
        if fetcher is not None:
            rate = fetcher.get_current_rate(from_currency, to_currency)
            if rate is not None:
                return rate
        ticker_symbol = f"{from_currency}{to_currency}=X"
        try:
            ticker = yf.Ticker(ticker_symbol)
            hist = ticker.history(period="2d")
            if hist is not None and not hist.empty and "Close" in hist.columns:
                price = float(hist["Close"].iloc[-1])
                return Decimal(str(price))
        except Exception as e:
            logger.warning(
                "Failed to fetch FX rate %s→%s: %s",
                from_currency,
                to_currency,
                e,
            )
        return None

    def get_historical_fx_series(
        self,
        from_currency: str,
        to_currency: str,
        start_date: date,
        end_date: date,
    ) -> pd.Series | None:
        """
        Return a Series of exchange rates so that amount_from * rate = amount_to.
        Index: DatetimeIndex (dates). Returns None if fetcher is unavailable or fails.
        """
        if from_currency == to_currency:
            idx = pd.date_range(start=start_date, end=end_date, freq="D")
            return pd.Series(1.0, index=pd.DatetimeIndex(idx))
        fetcher = self._get_fx_fetcher()
        if fetcher is None:
            return None
        return fetcher.get_historical_fx_series(from_currency, to_currency, start_date, end_date)

    def get_daily_rates(
        self,
        from_currency: str,
        to_currency: str,
        start_date: date,
        end_date: date,
    ) -> dict[date, Decimal]:
        """
        Exchange rate for each day of the range. Weekends and holidays get the last
        earlier rate; days without a rate from the past week are left out.
        """
        key = (from_currency, to_currency)
        cached = self._daily_cache.get(key)
        if cached is None or start_date < cached[0] or end_date > cached[1]:
            if cached is not None:
                start_date, end_date = min(start_date, cached[0]), max(end_date, cached[1])
            rates = self._fetch_daily_rates(from_currency, to_currency, start_date, end_date)
            if not rates:
                return {}  # not cached: the source may be down only for a moment
            cached = self._daily_cache[key] = (start_date, end_date, rates)
        return cached[2]

    def _fetch_daily_rates(
        self, from_currency: str, to_currency: str, start_date: date, end_date: date
    ) -> dict[date, Decimal]:
        first_day = start_date - timedelta(days=MAX_RATE_AGE_DAYS)
        series = self.get_historical_fx_series(from_currency, to_currency, first_day, end_date)
        if series is None:
            return {}
        quotes = {
            pd.Timestamp(day).date(): Decimal(str(rate))
            for day, rate in series.items()
            if pd.notna(rate) and rate > 0
        }
        filled = fill_forward(quotes, first_day, end_date, MAX_RATE_AGE_DAYS)
        return {day: rate for day, rate in filled.items() if day >= start_date}

    def convert_series(self, series: pd.Series, from_currency: str, to_currency: str) -> pd.Series:
        """
        Convert a time series of amounts, each at the rate of its day.
        Raises MissingFxRateError if any of the days has no rate.
        """
        if from_currency == to_currency or series.empty:
            return series
        days = [timestamp.date() for timestamp in series.index]
        rates = self.get_daily_rates(from_currency, to_currency, min(days), max(days))
        missing = [day for day in days if day not in rates]
        if missing:
            raise MissingFxRateError(
                f"No {from_currency}/{to_currency} rate for {len(missing)} day(s), "
                f"first {missing[0]}"
            )
        return series * [float(rates[day]) for day in days]
