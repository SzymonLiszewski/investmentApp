"""
Shared utilities for the portfolio app.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal

DATE_FORMAT = "%Y-%m-%d"


def parse_date(
    value: str | None,
    default: date,
    param_name: str = "date",
) -> tuple[date, str | None]:
    """
    Parse a single date from string (YYYY-MM-DD).
    Returns (date, error_message). If value is missing or empty, returns (default, None).
    If value is invalid, returns (default, error_message). Otherwise (parsed_date, None).
    """
    if not value or not value.strip():
        return default, None
    try:
        return datetime.strptime(value.strip(), DATE_FORMAT).date(), None
    except ValueError:
        return default, f"Invalid {param_name} format. Use YYYY-MM-DD"


def days_between(start_date: date, end_date: date) -> list[date]:
    """Every day from *start_date* to *end_date*, both included."""
    return [start_date + timedelta(days=n) for n in range((end_date - start_date).days + 1)]


def fill_forward(
    quotes: dict[date, Decimal],
    start_date: date,
    end_date: date,
    max_age_days: int | None = None,
) -> dict[date, Decimal]:
    """
    Quote for every day of the range: that day's or the last earlier one. Days with
    no such quote, or only one older than *max_age_days*, are left out.
    """
    filled: dict[date, Decimal] = {}
    last_day = None
    for day in days_between(start_date, end_date):
        if day in quotes:
            last_day = day
        if last_day is None:
            continue
        if max_age_days is None or (day - last_day).days <= max_age_days:
            filled[day] = quotes[last_day]
    return filled
