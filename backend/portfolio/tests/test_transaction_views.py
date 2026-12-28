"""
Tests for the paths that create transactions: the POST endpoint and the demo seed.
"""

from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.urls import reverse
from rest_framework.test import APITestCase

from base.models import Asset
from portfolio.models import Transactions, UserAsset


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

    def test_post_oversell_returns_400_and_changes_nothing(self):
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
        self.assertEqual(Transactions.objects.count(), 0)
        self.assertEqual(UserAsset.objects.get().quantity, Decimal("1"))

    def test_demo_seed_creates_transactions_and_position(self):
        call_command("seed_demo_transactions", skip_snapshots=True, stdout=StringIO())

        self.assertEqual(Transactions.objects.count(), 3)
        self.assertEqual(UserAsset.objects.get().quantity, Decimal("10"))
