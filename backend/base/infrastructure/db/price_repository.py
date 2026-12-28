"""
Repository for persisting and querying PriceHistory records.
"""

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pandas as pd

from base.infrastructure.interfaces.market_data_fetcher import (
    CryptoDataFetcher,
    StockDataFetcher,
)
from base.infrastructure.interfaces.price_repository import AbstractPriceRepository
from base.models import Asset, CurrentPrice, PriceHistory

logger = logging.getLogger(__name__)

# How long a current price from DB is considered fresh (then we refetch from API).
CURRENT_PRICE_MAX_AGE = timedelta(minutes=15)


class PriceRepository(AbstractPriceRepository):
    """Handles persistence and retrieval of historical and current price data."""

    def get_current_price(
        self,
        symbol: str,
        fetcher: StockDataFetcher | CryptoDataFetcher,
        asset: Asset | None = None,
    ) -> Decimal | None:
        """
        Return the current price for the symbol. Uses CurrentPrice from DB if present
        and not older than CURRENT_PRICE_MAX_AGE, otherwise fetches from the fetcher,
        saves to DB and returns.
        """
        try:
            current = CurrentPrice.objects.filter(symbol=symbol).first()
            if current is not None:
                now = datetime.now(UTC)
                updated = current.updated_at
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=UTC)
                if now - updated <= CURRENT_PRICE_MAX_AGE:
                    return current.price
        except Exception as e:
            logger.warning("Failed to read cached current price for %s: %s", symbol, e)

        logger.info("Fetching current price from external API: symbol=%s", symbol)
        try:
            price = fetcher.get_current_price(symbol)
        except Exception as e:
            logger.warning("Failed to fetch current price for %s: %s", symbol, e)
            return None

        if price is None:
            return None

        currency = "USD"
        try:
            currency = fetcher.get_currency(symbol) or "USD"
        except Exception as e:
            logger.warning("Failed to fetch currency for %s, assuming USD: %s", symbol, e)

        try:
            CurrentPrice.objects.update_or_create(
                symbol=symbol,
                defaults={
                    "price": price,
                    "currency": currency,
                    "asset": asset,
                },
            )
        except Exception as e:
            logger.warning("Failed to save current price for %s: %s", symbol, e)

        return price

    def get_price_history(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
        fetcher: StockDataFetcher | CryptoDataFetcher,
        asset: Asset | None = None,
    ) -> dict[date, Decimal]:
        """
        Return historical closing prices for each day in [start_date, end_date].
        If data is missing or incomplete in the DB, fetches it from the fetcher
        internally and then returns the prices. Callers do not need to check
        or fill data themselves.
        """
        self._ensure_prices_for_range(symbol, start_date, end_date, fetcher, asset=asset)
        return self.get_close_prices(symbol, start_date, end_date)

    def _ensure_prices_for_range(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
        fetcher: StockDataFetcher | CryptoDataFetcher,
        asset: Asset | None = None,
    ) -> int:
        """
        Internal: fetch from API when we have no data, or when we're missing
        data at the start (earliest in DB > start_date) or at the end
        (latest in DB < end_date). Gaps in the middle are normal and do not
        trigger a fetch.
        """
        existing_dates = set(
            PriceHistory.objects.filter(
                symbol=symbol,
                date__gte=start_date,
                date__lte=end_date,
            ).values_list("date", flat=True)
        )
        earliest_in_range = min(existing_dates) if existing_dates else None
        latest_in_range = max(existing_dates) if existing_dates else None

        ranges_to_fetch: list[tuple[date, date]] = []
        if earliest_in_range is None:
            ranges_to_fetch.append((start_date, end_date))
        else:
            if earliest_in_range > start_date:
                ranges_to_fetch.append((start_date, earliest_in_range - timedelta(days=1)))
            if latest_in_range < end_date:
                ranges_to_fetch.append((latest_in_range + timedelta(days=1), end_date))

        if not ranges_to_fetch:
            return 0

        total_created = 0
        for fetch_start, fetch_end in ranges_to_fetch:
            logger.info(
                "Fetching prices from external API: symbol=%s, range=%s to %s",
                symbol,
                fetch_start,
                fetch_end,
            )
            try:
                data = fetcher.get_historical_prices([symbol], fetch_start, fetch_end)
            except Exception as e:
                logger.warning(
                    "Failed to fetch historical prices for %s [%s, %s]: %s",
                    symbol,
                    fetch_start,
                    fetch_end,
                    e,
                )
                continue

            series = data.get(symbol)
            if series is None or series.empty:
                continue

            prices_to_save: list[dict[str, Decimal | None]] = []
            for ts, close in series.items():
                day = ts.date() if hasattr(ts, "date") else ts
                if day in existing_dates or not (fetch_start <= day <= fetch_end):
                    continue
                if close is None or (isinstance(close, float) and pd.isna(close)):
                    continue
                prices_to_save.append(
                    {
                        "date": day,
                        "close": Decimal(str(close)),
                    }
                )

            if prices_to_save:
                total_created += self.save_prices(symbol, prices_to_save, asset=asset)
                existing_dates.update(row["date"] for row in prices_to_save)

        return total_created

    def save_prices(
        self,
        symbol: str,
        prices: list[dict[str, Decimal | None]],
        asset: Asset | None = None,
    ) -> int:
        """
        Save or update price history for a symbol.
        Each dict in prices should have 'date' and 'close'; may include 'open', 'high', 'low', 'volume'.
        Returns the number of records created or updated.

        All rows go in as one bulk upsert: concurrent requests filling the same
        range would otherwise fail on SQLite with "database is locked".
        """
        rows: dict[date, PriceHistory] = {}
        for row in prices:
            day = row.get("date")
            if not day:
                continue
            if isinstance(day, str):
                day = datetime.strptime(day, "%Y-%m-%d").date()
            rows[day] = PriceHistory(
                symbol=symbol,
                date=day,
                asset=asset,
                open=row.get("open"),
                high=row.get("high"),
                low=row.get("low"),
                close=row["close"],
                volume=row.get("volume"),
            )
        if not rows:
            return 0
        PriceHistory.objects.bulk_create(
            rows.values(),
            update_conflicts=True,
            unique_fields=["symbol", "date"],
            update_fields=["asset", "open", "high", "low", "close", "volume"],
        )
        return len(rows)

    def get_by_symbol_and_date_range(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
    ):
        """Return PriceHistory queryset for symbol within [start_date, end_date]."""
        return PriceHistory.objects.filter(
            symbol=symbol,
            date__gte=start_date,
            date__lte=end_date,
        ).order_by("date")

    def get_latest_date(self, symbol: str) -> date | None:
        """Return the most recent date we have data for this symbol, or None."""
        latest = (
            PriceHistory.objects.filter(symbol=symbol)
            .order_by("-date")
            .values_list("date", flat=True)
            .first()
        )
        return latest

    def get_last_close_before(self, symbol: str, day: date) -> tuple[date, Decimal] | None:
        """Return (date, close) of the newest record older than *day*, or None."""
        return (
            PriceHistory.objects.filter(symbol=symbol, date__lt=day)
            .order_by("-date")
            .values_list("date", "close")
            .first()
        )

    def get_close_prices(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
    ) -> dict[date, Decimal]:
        """Return mapping of date -> close price for the given symbol and range."""
        qs = self.get_by_symbol_and_date_range(symbol, start_date, end_date)
        return {obj.date: obj.close for obj in qs}
