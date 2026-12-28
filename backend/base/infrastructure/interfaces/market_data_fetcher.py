"""
Abstract base classes for fetching market data.
"""

import logging
from abc import ABC, abstractmethod
from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


class StockDataFetcher(ABC):
    """Abstract base class for fetching stock market data."""

    @abstractmethod
    def get_current_price(self, symbol: str) -> Decimal | None:
        """Get the current price of a stock."""
        pass

    @abstractmethod
    def get_stock_info(self, symbol: str) -> dict[str, Any] | None:
        """Get detailed information about a stock."""
        pass

    @abstractmethod
    def get_currency(self, symbol: str) -> str | None:
        """Get the currency of a stock."""
        pass

    @abstractmethod
    def get_historical_prices(
        self,
        symbols: list[str],
        start_date: date,
        end_date: date,
    ) -> dict[str, pd.Series]:
        """Batch-download historical Close prices for multiple stock symbols."""
        pass


class CryptoDataFetcher(ABC):
    """Abstract base class for fetching cryptocurrency market data."""

    @abstractmethod
    def get_current_price(self, symbol: str) -> Decimal | None:
        """Get the current price of a cryptocurrency pair."""
        pass

    @abstractmethod
    def get_currency(self, symbol: str) -> str | None:
        """Get the quote currency of the pair."""
        pass

    @abstractmethod
    def get_historical_prices(
        self,
        symbols: list[str],
        start_date: date,
        end_date: date,
    ) -> dict[str, pd.Series]:
        """Batch-download historical Close prices for crypto symbols."""
        pass

    def get_crypto_info(self, symbol: str) -> dict[str, Any] | None:
        """Get detailed information about a cryptocurrency (optional)."""
        price = self.get_current_price(symbol)
        currency = self.get_currency(symbol)
        if price is None or currency is None:
            return None
        return {
            "symbol": symbol,
            "current_price": price,
            "currency": currency,
        }


class FXDataFetcher(ABC):
    """Abstract base class for fetching FX (exchange rate) data."""

    @abstractmethod
    def get_historical_fx_series(
        self,
        from_currency: str,
        to_currency: str,
        start_date: date,
        end_date: date,
    ) -> pd.Series | None:
        """
        Return a Series of exchange rates so that amount_in_from * rate = amount_in_to.
        Index: DatetimeIndex (dates). Used for converting time series to another currency.
        """
        pass

    @abstractmethod
    def get_current_rate(self, from_currency: str, to_currency: str) -> Decimal | None:
        """
        Return current exchange rate so that amount_in_from * rate = amount_in_to.
        Used for converting a single value (e.g. benchmark profit) to user currency.
        """
        pass
