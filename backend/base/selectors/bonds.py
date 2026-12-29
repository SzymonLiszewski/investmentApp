"""
Read-only queries for bonds.
"""

from base.models import Asset


def get_bond_series(user, bond_type: str | None = None):
    """Bonds from the shared catalog and the user's own ones."""
    bonds = Asset.objects.visible_to(user).filter(asset_type=Asset.AssetType.BONDS)
    return bonds.filter(bond_type=bond_type) if bond_type else bonds


def get_bond(user, asset_id) -> Asset | None:
    return get_bond_series(user).filter(id=asset_id).first()
