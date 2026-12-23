"""
Bond value and accrued interest for the bond calculator.
"""
from datetime import date
from decimal import Decimal
from typing import Optional

from portfolio.services.calculators import BondCalculator

_TERM_FIELDS = (
    'maturity_date', 'interest_rate_type', 'interest_rate', 'wibor_margin',
    'inflation_margin', 'base_interest_rate',
)


def bond_terms_from_asset(bond) -> dict:
    terms = {name: getattr(bond, name) for name in _TERM_FIELDS}
    terms['bond_type'] = bond.bond_type
    terms['face_value'] = bond.face_value or Decimal('100')
    terms['wibor_type'] = '3M'
    return terms


def bond_terms_from_input(data) -> dict:
    return {name: data.get(name) for name in (*_TERM_FIELDS, 'face_value', 'wibor_type')}


def calculate_bond_value(
    terms: dict,
    quantity: Decimal,
    purchase_date: date,
    projected_inflation: Optional[Decimal] = None,
) -> Optional[dict]:
    """Return the calculator result, or None if the bond cannot be valued."""
    asset_data = {**terms, 'quantity': quantity, 'purchase_date': purchase_date}
    calculator = BondCalculator(projected_inflation=projected_inflation)
    rate = calculator.get_current_interest_rate(asset_data, purchase_date)
    current_value = calculator.get_current_value(asset_data)
    if current_value is None:
        return None

    total_face_value = terms.get('face_value', Decimal('100')) * quantity
    return {
        'current_value': float(current_value),
        'interest_rate': float(rate) if rate else None,
        'interest_accrued': float(_accrued_interest(total_face_value, rate, purchase_date)),
        'face_value_total': float(total_face_value),
        'quantity': float(quantity),
    }


def _accrued_interest(total_face_value, rate, purchase_date) -> Decimal:
    days = (date.today() - purchase_date).days
    if days <= 0 or not rate:
        return Decimal('0')
    return total_face_value * rate * Decimal(days) / Decimal('365') / Decimal('100')
