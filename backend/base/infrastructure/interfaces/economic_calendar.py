"""
Abstract base class for fetching economic calendar data.
"""

from abc import ABC, abstractmethod


class EconomicCalendarFetcher(ABC):
    """Abstract base class for economic calendar data providers."""

    @abstractmethod
    def get_earnings(self) -> list:
        """Fetch upcoming earnings calendar data."""
        pass

    @abstractmethod
    def get_ipo(self) -> list:
        """Fetch upcoming IPO calendar data."""
        pass
