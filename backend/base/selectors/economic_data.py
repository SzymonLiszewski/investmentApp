"""
Selectors for economic data (WIBOR, inflation).
Pure read-only access from the database - no business logic.
"""
from datetime import datetime
from decimal import Decimal

from base.models import EconomicData


def get_latest_economic_data() -> EconomicData | None:
    return EconomicData.objects.order_by('-date').first()


def get_economic_data_for_date(target_date) -> EconomicData | None:
    """Returns economic data for the given date or the nearest earlier record."""
    if isinstance(target_date, str):
        target_date = datetime.strptime(target_date, '%Y-%m-%d').date()
    elif isinstance(target_date, datetime):
        target_date = target_date.date()
    try:
        return EconomicData.objects.get(date=target_date)
    except EconomicData.DoesNotExist:
        return (
            EconomicData.objects.filter(date__lte=target_date)
            .order_by('-date')
            .first()
        )


def get_latest_wibor(wibor_type: str = '3M') -> Decimal | None:
    latest = get_latest_economic_data()
    if not latest:
        return None
    if wibor_type.upper() == '6M':
        return latest.wibor_6m
    return latest.wibor_3m


def get_latest_inflation() -> Decimal | None:
    latest = get_latest_economic_data()
    if not latest:
        return None
    return latest.inflation_cpi


def get_inflation_for_date(target_date) -> Decimal | None:
    data = get_economic_data_for_date(target_date)
    if not data:
        return None
    return data.inflation_cpi


def get_wibor_for_date(target_date, wibor_type: str = '3M') -> Decimal | None:
    data = get_economic_data_for_date(target_date)
    if not data:
        return None
    if wibor_type.upper() == '6M':
        return data.wibor_6m
    return data.wibor_3m


def get_economic_data_history(start_date=None, end_date=None, limit: int = 50):
    """Newest first, optionally limited to a date range."""
    queryset = EconomicData.objects.all()
    if start_date:
        queryset = queryset.filter(date__gte=start_date)
    if end_date:
        queryset = queryset.filter(date__lte=end_date)
    return queryset.order_by('-date')[:limit]
