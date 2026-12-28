from decimal import Decimal

from base.models import EconomicData


def save_economic_data(date, wibor_3m, wibor_6m, inflation_cpi):
    """Create or update the record of a date. Returns (record, created)."""
    return EconomicData.objects.update_or_create(
        date=date,
        defaults={
            "wibor_3m": Decimal(str(wibor_3m)),
            "wibor_6m": Decimal(str(wibor_6m)),
            "inflation_cpi": Decimal(str(inflation_cpi)),
        },
    )
