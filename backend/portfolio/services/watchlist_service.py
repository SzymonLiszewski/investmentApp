"""
Adding and removing assets on a user's watchlist.
"""

from typing import TYPE_CHECKING

from rest_framework.exceptions import ValidationError

from base.models import Asset
from portfolio.models import WatchlistItem

if TYPE_CHECKING:
    from django.contrib.auth.models import User

MAX_WATCHLIST_ITEMS = 30


def add_to_watchlist(user: "User", asset: Asset) -> tuple[WatchlistItem, bool]:
    """
    Add an asset and return (item, created). Adding it again returns the
    existing item. Raises ValidationError when the list is full.
    """
    existing = WatchlistItem.objects.filter(owner=user, asset=asset).first()
    if existing:
        return existing, False
    if WatchlistItem.objects.filter(owner=user).count() >= MAX_WATCHLIST_ITEMS:
        raise ValidationError(
            {"asset_id": [f"The watchlist can hold at most {MAX_WATCHLIST_ITEMS} assets."]}
        )
    return WatchlistItem.objects.get_or_create(owner=user, asset=asset)


def remove_from_watchlist(user: "User", asset_id: int) -> None:
    """Remove an asset; does nothing when it is not on the user's list."""
    WatchlistItem.objects.filter(owner=user, asset_id=asset_id).delete()
