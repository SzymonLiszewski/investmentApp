"""
Selectors for the user's watchlist.
"""

from typing import TYPE_CHECKING

from portfolio.models import WatchlistItem

if TYPE_CHECKING:
    from django.contrib.auth.models import User


def get_watchlist(user: "User"):
    """The user's watchlist items, in the order they were added."""
    return WatchlistItem.objects.filter(owner=user).select_related("asset")
