"""
Tests for transaction listing, creation and the demo seed.
"""

from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from base.models import Asset
from portfolio.models import Transactions, UserAsset


class TransactionPaginationTests(APITestCase):
    def test_pages_only_include_the_current_users_transactions_in_stable_order(self):
        user = User.objects.create_user(username="alice")
        other = User.objects.create_user(username="bob")
        asset = Asset.objects.create(symbol="ABC", name="ABC")
        for owner, day, reference in [
            (user, 2, "first"),
            (user, 2, "second"),
            (user, 1, "older"),
            (other, 3, "private"),
        ]:
            Transactions.objects.create(
                owner=owner, product=asset, date=date(2026, 1, day), external_id=reference
            )

        url = reverse("transactions")
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_authenticate(user)
        page = self.client.get(url, {"page_size": 2}).data
        self.assertEqual(page["count"], 3)
        self.assertEqual([row["external_id"] for row in page["results"]], ["second", "first"])
        last = self.client.get(page["next"]).data
        self.assertEqual([row["external_id"] for row in last["results"]], ["older"])
        self.assertIsNone(last["next"])


class CreateTransactionViewTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="demo", password="x")
        self.asset = Asset.objects.create(
            symbol="TEST.WA", name="Test", asset_type=Asset.AssetType.STOCKS
        )

    @patch("portfolio.services.transaction_service.PortfolioSnapshotService")
    def test_post_saves_transaction_and_position(self, _snapshots):
        self.client.force_authenticate(self.user)

        response = self.client.post(
            reverse("transactions"),
            {
                "symbol": "TEST.WA",
                "asset_type": "stocks",
                "transactionType": "B",
                "quantity": "2",
                "price": "10",
                "date": "2026-01-15",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["product"], self.asset.id)
        self.assertEqual(Transactions.objects.get().quantity, Decimal("2"))
        self.assertEqual(UserAsset.objects.get().quantity, Decimal("2"))

    @override_settings(USE_MOCK_DATA_FETCHER=True)
    def test_value_history_is_ready_right_after_post(self):
        self.client.force_authenticate(self.user)
        day = date.today() - timedelta(days=2)

        self.client.post(
            reverse("transactions"),
            {
                "symbol": "TEST.WA",
                "asset_type": "stocks",
                "transactionType": "B",
                "quantity": "2",
                "price": "10",
                "date": day.isoformat(),
            },
            format="json",
        )
        history = self.client.get(reverse("portfolio_value_history")).data

        self.assertEqual(
            [point["date"] for point in history],
            [(day + timedelta(days=i)).isoformat() for i in range(3)],
        )
        self.assertEqual({point["total_invested"] for point in history}, {20.0})

    @patch("portfolio.services.transaction_service.PortfolioSnapshotService")
    def test_post_oversell_returns_400_and_changes_nothing(self, snapshots):
        UserAsset.objects.create(owner=self.user, ownedAsset=self.asset, quantity=Decimal("1"))
        self.client.force_authenticate(self.user)

        response = self.client.post(
            reverse("transactions"),
            {
                "symbol": "TEST.WA",
                "asset_type": "stocks",
                "transactionType": "S",
                "quantity": "2",
                "price": "10",
                "date": "2026-01-15",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("quantity", response.data)
        snapshots.assert_not_called()
        self.assertEqual(Transactions.objects.count(), 0)
        self.assertEqual(UserAsset.objects.get().quantity, Decimal("1"))

    def test_demo_seed_creates_transactions_and_position(self):
        call_command("seed_demo_transactions", skip_snapshots=True, stdout=StringIO())

        self.assertEqual(Transactions.objects.count(), 3)
        self.assertEqual(UserAsset.objects.get().quantity, Decimal("10"))
