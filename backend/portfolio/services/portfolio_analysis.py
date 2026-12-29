"""
Portfolio risk indicators (Sharpe, Sortino, Alpha) and benchmark data.
"""

import logging
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

import numpy as np
import pandas as pd

from base.infrastructure.db import PriceRepository
from base.services import get_default_stock_fetcher
from portfolio.selectors import get_portfolio_snapshots
from portfolio.services.currency_converter import CurrencyConverter, MissingFxRateError

if TYPE_CHECKING:
    from base.infrastructure.interfaces.market_data_fetcher import StockDataFetcher

logger = logging.getLogger(__name__)

DEFAULT_BENCHMARK_TICKER = "^GSPC"
ANNUALIZATION_DAYS = 252
RISK_FREE_RATE = 0.01  # 1% per year


def _to_date(d):
    """Convert to date for fetcher API (accepts date or datetime or YYYY-MM-DD string)."""
    if isinstance(d, date) and not isinstance(d, datetime):
        return d
    if isinstance(d, datetime):
        return d.date()
    return datetime.strptime(str(d)[:10], "%Y-%m-%d").date()


def get_benchmark_series(
    start_date,
    end_date,
    ticker: str = DEFAULT_BENCHMARK_TICKER,
    stock_data_fetcher: Optional["StockDataFetcher"] = None,
) -> pd.Series | None:
    """
    Fetch benchmark (e.g. S&P 500) price series for the given date range.

    Uses PriceRepository (DB + fetcher fallback). Returns a pandas Series with
    DatetimeIndex and close prices, or None if fetch fails or returns empty.
    """
    fetcher = stock_data_fetcher or get_default_stock_fetcher()
    start = _to_date(start_date)
    end = _to_date(end_date)
    try:
        repo = PriceRepository()
        prices = repo.get_price_history(ticker, start, end, fetcher)
    except Exception:
        return None
    if not prices:
        return None
    series = pd.Series({d: float(v) for d, v in prices.items()})
    if series.empty:
        return None
    series.index = pd.DatetimeIndex(series.index)
    return series.sort_index()


def _simulate_benchmark_value(
    cash_flow_series: pd.Series,
    benchmark_price_series: pd.Series,
) -> pd.Series:
    """
    Simulate benchmark portfolio value over time with the same cash flows.

    On each day, CF_t is invested in (or withdrawn from) the benchmark at that day's
    price. Returns a Series of portfolio value (units * price) aligned to
    cash_flow_series index.
    """
    idx = cash_flow_series.index
    bench = benchmark_price_series.reindex(idx).ffill()
    # Division by 0 or NaN in price can result in inf/-inf, so we replace them with zero to avoid distorting the number of units.
    units = (cash_flow_series.fillna(0) / bench).replace([np.inf, -np.inf], 0).fillna(0).cumsum()
    return units * bench


def snapshots_to_value_series(
    snapshots: Iterable,
) -> tuple[pd.Series, pd.Series]:
    """
    Build portfolio value and total invested pandas Series from snapshot iterable.
    Each snapshot must have .date, .total_value, .total_invested.
    Returns (portfolio_value_series, total_invested_series) with DatetimeIndex.
    """
    snapshots = list(snapshots)
    if not snapshots:
        return pd.Series(dtype=float), pd.Series(dtype=float)
    index = pd.DatetimeIndex([s.date for s in snapshots])
    portfolio_value_series = pd.Series(
        index=index,
        data=[float(s.total_value) for s in snapshots],
    )
    total_invested_series = pd.Series(
        index=index,
        data=[float(s.total_invested) for s in snapshots],
    )
    return portfolio_value_series, total_invested_series


def _cash_flows(total_invested: pd.Series) -> pd.Series:
    """Money added or withdrawn each day; the first day is everything invested so far."""
    return total_invested.diff().fillna(total_invested.iloc[0])


def _portfolio_returns(portfolio_value: pd.Series, total_invested: pd.Series | None) -> pd.Series:
    """Daily returns; with total_invested, deposits and withdrawals are excluded."""
    if total_invested is None:
        return portfolio_value.pct_change().dropna()
    previous = portfolio_value.shift(1)
    # r_t = (V_t - V_{t-1} - CF_t) / V_{t-1}; avoid div by zero
    returns = (portfolio_value - previous - _cash_flows(total_invested)) / previous.replace(
        0, np.nan
    )
    returns = returns.dropna()
    return returns[np.isfinite(returns)]


def _annualized_ratio(excess_return: float, deviation: float) -> float | None:
    if deviation == 0 or np.isnan(deviation):
        return None
    return float(excess_return / deviation * np.sqrt(ANNUALIZATION_DAYS))


def _benchmark_comparison(
    portfolio_value: pd.Series,
    benchmark_data: pd.Series,
    total_invested: pd.Series,
) -> tuple[float | None, float | None]:
    """
    Return (alpha, benchmark profit): the excess profit over the benchmark bought
    with the same cash flows, relative to the money invested.
    """
    invested = float(total_invested.iloc[-1])
    prices = benchmark_data.reindex(portfolio_value.index).ffill()
    benchmark_value = _simulate_benchmark_value(_cash_flows(total_invested), prices).iloc[-1]
    if pd.isna(benchmark_value) or invested <= 0:
        return None, None
    portfolio_profit = float(portfolio_value.iloc[-1]) - invested
    benchmark_profit = float(benchmark_value) - invested
    return float((portfolio_profit - benchmark_profit) / invested), benchmark_profit


def _capm_alpha(portfolio_returns: pd.Series, benchmark_data: pd.Series) -> float | None:
    """Annualized intercept of portfolio returns regressed on benchmark returns."""
    benchmark_returns = benchmark_data.pct_change().dropna()
    common = portfolio_returns.index.intersection(benchmark_returns.index)
    if len(common) < 2:
        return None
    portfolio = portfolio_returns.reindex(common).dropna()
    benchmark = benchmark_returns.reindex(common).dropna()
    valid = portfolio.notna() & benchmark.notna()
    portfolio, benchmark = portfolio[valid], benchmark[valid]
    if len(portfolio) < 2:
        return None
    try:
        _, alpha_daily = np.polyfit(benchmark.values, portfolio.values, 1)
    except (np.linalg.LinAlgError, ValueError, TypeError):
        return None
    return float(alpha_daily * ANNUALIZATION_DAYS)


def calculateIndicators(
    portfolio_value: pd.Series,
    benchmark_data: pd.Series,
    total_invested_series: pd.Series | None = None,
):
    """
    Compute Sharpe, Sortino and Alpha from portfolio and benchmark series.

    When total_invested_series is provided:
    - Returns are cash-flow adjusted, so deposits/withdrawals do not distort
      Sharpe and Sortino.
    - Alpha = (portfolio_profit - benchmark_profit) / total_invested, i.e. excess
      return vs benchmark over the period (point-in-time comparison).

    When total_invested_series is not provided, falls back to pct_change returns
    and CAPM alpha (legacy). Annualization uses 252 trading days.

    Returns (sharpe, sortino, alpha, benchmark_profit).
    """
    for series in (portfolio_value, benchmark_data):
        if not isinstance(series, pd.Series) or series.empty:
            return None, None, None, None

    use_cash_flows = (
        isinstance(total_invested_series, pd.Series)
        and not total_invested_series.empty
        and total_invested_series.index.equals(portfolio_value.index)
    )
    invested = total_invested_series if use_cash_flows else None

    returns = _portfolio_returns(portfolio_value, invested)
    if len(returns) < 2:
        return None, None, None, None

    excess_return = returns.mean() - RISK_FREE_RATE / ANNUALIZATION_DAYS
    sharpe = _annualized_ratio(excess_return, returns.std())
    # Sortino uses the downside deviation only
    sortino = _annualized_ratio(excess_return, returns[returns < 0].std())

    if use_cash_flows:
        alpha, benchmark_profit = _benchmark_comparison(portfolio_value, benchmark_data, invested)
    else:
        alpha, benchmark_profit = _capm_alpha(returns, benchmark_data), None
    return sharpe, sortino, alpha, benchmark_profit


# -100 makes the frontend show "No data" (IndicatorsGaugeChart convention)
NO_DATA = -100


def get_portfolio_indicators(user, currency: str, start_date: date, end_date: date) -> dict:
    """Sharpe, Sortino and Alpha of the user's snapshots against the benchmark."""
    no_data = {"sharpe": NO_DATA, "sortino": NO_DATA, "alpha": NO_DATA}
    snapshots = get_portfolio_snapshots(user, currency, start_date, end_date)
    if not snapshots:
        return no_data

    value_series, invested_series = snapshots_to_value_series(snapshots)

    # The benchmark is in USD; convert with the historical rate of each day
    if currency != "USD":
        converter = CurrencyConverter()
        try:
            invested_series = converter.convert_series(invested_series, currency, "USD")
            value_series = converter.convert_series(value_series, currency, "USD")
        except MissingFxRateError as e:
            logger.warning("Portfolio indicators not calculated: %s", e)
            return no_data

    benchmark = get_benchmark_series(start_date, end_date)
    if benchmark is None or benchmark.empty:
        return no_data

    # The benchmark has only trading days; snapshots are every calendar day
    benchmark = benchmark.reindex(value_series.index).ffill().bfill()

    sharpe, sortino, alpha, benchmark_profit_usd = calculateIndicators(
        value_series, benchmark, total_invested_series=invested_series
    )
    result = {
        name: value if value is not None else NO_DATA
        for name, value in (("sharpe", sharpe), ("sortino", sortino), ("alpha", alpha))
    }
    benchmark_profit = _from_usd(benchmark_profit_usd, currency)
    if benchmark_profit is not None:
        result["benchmark_profit"] = benchmark_profit
    return result


def _from_usd(amount: float | None, currency: str) -> float | None:
    """Convert a USD amount at today's rate, for display."""
    if amount is None:
        return None
    if currency == "USD":
        return float(amount)
    converted = CurrencyConverter().convert(Decimal(str(amount)), "USD", currency)
    return float(converted) if converted is not None else None
