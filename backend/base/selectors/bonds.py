"""
Read-only queries for bonds.
"""
from typing import Optional

from base.models import Asset


def get_bond_series(bond_type: Optional[str] = None):
    bonds = Asset.objects.filter(asset_type=Asset.AssetType.BONDS)
    return bonds.filter(bond_type=bond_type) if bond_type else bonds


def get_bond(asset_id) -> Optional[Asset]:
    return get_bond_series().filter(id=asset_id).first()
