"""Tests for the daily task that extends every user's value history."""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from backend.celery import app
from base.models import Asset
from portfolio.models import PortfolioSnapshot, Transactions
from portfolio.services.portfolio_snapshots import (
    PortfolioSnapshotService,
    fill_all_users_to_today,
)
from portfolio.tasks import fill_portfolio_snapshots


@override_settings(USE_MOCK_DATA_FETCHER=True)
class FillPortfolioSnapshotsTests(TestCase):
    def setUp(self):
        self.today = date.today()
        self.asset = Asset.objects.create(
            symbol="TEST.WA", name="Test", asset_type=Asset.AssetType.STOCKS
        )

    def _user_with_buy(self, name, days_ago):
        user = User.objects.create_user(username=name, password="x")
        Transactions.objects.create(
            owner=user,
            product=self.asset,
            quantity=Decimal("1"),
            price=Decimal("10"),
            date=self.today - timedelta(days=days_ago),
            currency="PLN",
        )
        return user

    def _snapshot(self, user, days_ago, currency="PLN"):
        return PortfolioSnapshot.objects.create(
            user=user,
            currency=currency,
            date=self.today - timedelta(days=days_ago),
            total_value=Decimal("1"),
            total_invested=Decimal("1"),
        )

    def _days_ago(self, user):
        days = PortfolioSnapshot.objects.filter(user=user).values_list("date", flat=True)
        return [(self.today - day).days for day in days]

    def test_adds_days_missing_since_last_snapshot(self):
        user = self._user_with_buy("away", days_ago=5)
        older, last = self._snapshot(user, 5), self._snapshot(user, 4)

        fill_portfolio_snapshots.delay()

        self.assertEqual(self._days_ago(user), [5, 4, 3, 2, 1, 0])
        older.refresh_from_db()
        last.refresh_from_db()
        self.assertEqual(older.total_invested, Decimal("1"))
        self.assertEqual(last.total_invested, Decimal("10"))

    def test_fills_gap_in_the_middle(self):
        user = self._user_with_buy("gap", days_ago=3)
        for days_ago in (3, 1, 0):
            self._snapshot(user, days_ago)

        fill_portfolio_snapshots.delay()

        self.assertEqual(self._days_ago(user), [3, 2, 1, 0])

    def test_currencies_viewed_before_are_updated_too(self):
        user = self._user_with_buy("usd", days_ago=2)
        self._snapshot(user, 2, currency="USD")

        fill_portfolio_snapshots.delay()

        for currency in ("PLN", "USD"):
            snapshots = PortfolioSnapshot.objects.filter(user=user, currency=currency)
            self.assertEqual(snapshots.count(), 3, currency)
        self.assertFalse(PortfolioSnapshot.objects.filter(currency="EUR").exists())

    def test_user_without_snapshots_gets_history_from_first_transaction(self):
        user = self._user_with_buy("new", days_ago=3)

        fill_portfolio_snapshots.delay()

        self.assertEqual(self._days_ago(user), [3, 2, 1, 0])

    def test_second_run_adds_no_duplicates(self):
        user = self._user_with_buy("twice", days_ago=3)

        fill_portfolio_snapshots.delay()
        fill_portfolio_snapshots.delay()

        self.assertEqual(self._days_ago(user), [3, 2, 1, 0])

    def test_user_without_transactions_is_skipped(self):
        User.objects.create_user(username="empty", password="x")

        self.assertEqual(fill_all_users_to_today(), 0)

    def test_failure_for_one_user_does_not_stop_others(self):
        broken = self._user_with_buy("broken", days_ago=1)
        healthy = self._user_with_buy("healthy", days_ago=1)
        fill = PortfolioSnapshotService.fill_snapshots_to_today

        def fail_for_broken(service, user):
            if user == broken:
                raise RuntimeError("boom")
            return fill(service, user)

        with (
            patch.object(PortfolioSnapshotService, "fill_snapshots_to_today", fail_for_broken),
            self.assertLogs("portfolio.services.portfolio_snapshots", "ERROR"),
        ):
            fill_all_users_to_today()

        self.assertEqual(self._days_ago(broken), [])
        self.assertEqual(self._days_ago(healthy), [1, 0])

    def test_time_limit_stops_the_whole_run(self):
        self._user_with_buy("slow", days_ago=1)

        with (
            patch.object(
                PortfolioSnapshotService,
                "fill_snapshots_to_today",
                side_effect=SoftTimeLimitExceeded,
            ),
            self.assertRaises(SoftTimeLimitExceeded),
        ):
            fill_all_users_to_today()

    def test_schedule_points_to_registered_task(self):
        entry = settings.CELERY_BEAT_SCHEDULE["daily-portfolio-snapshots"]

        self.assertEqual(entry["task"], fill_portfolio_snapshots.name)
        self.assertIn(entry["task"], app.tasks)
