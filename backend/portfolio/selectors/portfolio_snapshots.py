"""
Selectors for portfolio snapshots.
Pure read-only access from the database - no business logic.
"""

from datetime import date
from typing import TYPE_CHECKING

from portfolio.models import PortfolioSnapshot, Transactions
from portfolio.utils import days_between

if TYPE_CHECKING:
    from django.contrib.auth.models import User


def get_portfolio_snapshots(
    user: "User",
    currency: str,
    start_date: date,
    end_date: date,
):
    """
    Return portfolio snapshots for the given user, currency and date range.
    Ordered by date ascending.
    """
    return PortfolioSnapshot.objects.filter(
        user=user,
        currency=currency,
        date__gte=start_date,
        date__lte=end_date,
    ).order_by("date")


def get_days_without_snapshot(user: "User", currency: str) -> list[date]:
    """Days from the user's first transaction until today that have no snapshot."""
    first_day = (
        Transactions.objects.filter(owner=user)
        .order_by("date")
        .values_list("date", flat=True)
        .first()
    )
    if first_day is None:
        return []
    today = date.today()
    snapshots = get_portfolio_snapshots(user, currency, first_day, today)
    saved = set(snapshots.values_list("date", flat=True))
    return [day for day in days_between(first_day, today) if day not in saved]
