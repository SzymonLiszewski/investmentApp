"""Bonds entered by hand are visible only to the user who entered them."""

import importlib
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.apps import apps
from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from base.infrastructure.db import AssetRepository
from base.models import Asset
from portfolio.models import Transactions, UserAsset
from portfolio.services.transaction_import_service import (
    NormalizedTransactionImportRow,
    import_normalized_transactions,
)

BOND = {
    "name": "EDO1234",
    "asset_type": "bonds",
    "bond_type": "EDO",
    "maturity_date": "2099-01-01",
    "interest_rate_type": "fixed",
    "interest_rate": "6.50",
    "face_value": "100",
}


def make_bond(**fields):
    return Asset.objects.create(**{"name": "EDO1234", "asset_type": "bonds", **fields})


@patch("portfolio.services.transaction_service.PortfolioSnapshotService")
class PrivateBondTests(APITestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username="alice", password="x")
        self.bob = User.objects.create_user(username="bob", password="x")

    def buy(self, user, **data):
        self.client.force_authenticate(user)
        return self.client.post(
            reverse("transactions"),
            {
                "transactionType": "B",
                "quantity": "1",
                "price": "100",
                "date": "2026-01-15",
                **data,
            },
            format="json",
        )

    def ids(self, user, url, **params):
        self.client.force_authenticate(user)
        data = self.client.get(url, params).data
        if url == reverse("assets"):
            data = data["results"]
        return {asset["id"] for asset in data}

    def test_only_the_author_sees_the_bond(self, _snapshots):
        self.assertEqual(self.buy(self.alice, **BOND).status_code, 201)
        shared = make_bond(name="EDO shared")
        private = Asset.objects.get(name="EDO1234")
        self.assertEqual(private.created_by, self.alice)

        lists = (
            (reverse("search_assets"), {"q": "EDO"}),
            (reverse("assets"), {}),
            (reverse("bonds_series"), {}),
        )
        for url, params in lists:
            self.assertEqual(self.ids(self.alice, url, **params), {private.id, shared.id}, url)
            self.assertEqual(self.ids(self.bob, url, **params), {shared.id}, url)
            self.assertEqual(self.ids(None, url, **params), {shared.id}, url)

    def test_bond_cannot_be_used_by_id_by_others(self, _snapshots):
        private = make_bond(
            created_by=self.alice,
            maturity_date=date(2099, 1, 1),
            interest_rate_type="fixed",
            interest_rate=Decimal("5"),
        )
        calculation = {"asset_id": private.id, "quantity": 1}

        self.assertEqual(self.buy(self.bob, product=private.id).status_code, 400)
        response = self.client.post(reverse("bonds_calculate"), calculation, format="json")
        self.assertEqual(response.status_code, 404)

        self.assertEqual(self.buy(self.alice, product=private.id).status_code, 201)
        response = self.client.post(reverse("bonds_calculate"), calculation, format="json")
        self.assertEqual(response.status_code, 200)

    def test_same_name_keeps_each_users_own_terms(self, _snapshots):
        make_bond(interest_rate=Decimal("1.00"))
        self.buy(self.alice, **BOND)
        self.buy(self.bob, **{**BOND, "interest_rate": "7.25"})

        rates = {
            tx.owner.username: tx.product.interest_rate
            for tx in Transactions.objects.select_related("owner", "product")
        }
        self.assertEqual(rates, {"alice": Decimal("6.50"), "bob": Decimal("7.25")})

    def test_repeated_entry_uses_the_same_bond(self, _snapshots):
        self.buy(self.alice, **BOND)
        self.buy(self.alice, **BOND)
        self.assertEqual(UserAsset.objects.get().quantity, Decimal("2"))

        self.buy(self.alice, **{**BOND, "interest_rate": "7.25"})
        self.assertEqual(Asset.objects.filter(created_by=self.alice).count(), 2)

    def test_symbol_may_repeat_a_catalog_one(self, _snapshots):
        make_bond(symbol="EDO1234")
        self.assertEqual(self.buy(self.alice, **BOND, symbol="EDO1234").status_code, 201)
        self.assertEqual(Transactions.objects.get().product.created_by, self.alice)

    def test_lookup_without_terms_skips_other_users_bonds(self, _snapshots):
        make_bond(created_by=self.alice)
        shared = make_bond()
        self.buy(self.bob, name="EDO1234", asset_type="bonds")
        self.assertEqual(Transactions.objects.get().product, shared)

    def test_import_creates_private_bond(self, _snapshots):
        row = NormalizedTransactionImportRow(
            transaction_type="B",
            quantity=1,
            price=100,
            trade_date=date(2026, 1, 15),
            name="EDO1234",
            asset_type="bonds",
            interest_rate=Decimal("6.50"),
        )
        import_normalized_transactions(self.alice, [row], rebuild_snapshots=False)
        self.assertEqual(Asset.objects.get().created_by, self.alice)

    def test_new_stock_stays_shared(self, _snapshots):
        self.buy(self.alice, symbol="AAPL", name="Apple", asset_type="stocks")
        self.assertIsNone(Asset.objects.get().created_by)


class CatalogTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="x")

    def add(self):
        return self.client.post(reverse("assets"), {**BOND, "symbol": "EDO1234"}, format="json")

    def test_only_staff_can_add_to_the_catalog(self):
        self.assertIn(self.add().status_code, (401, 403))
        self.client.force_authenticate(self.user)
        self.assertEqual(self.add().status_code, 403)

        self.user.is_staff = True
        self.assertEqual(self.add().status_code, 201)
        self.assertIsNone(Asset.objects.get().created_by)
        self.assertEqual(self.add().status_code, 400)  # duplicate symbol

    def test_catalog_symbols_are_unique(self):
        make_bond(symbol="X1")
        make_bond(symbol="X1", created_by=self.user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_bond(symbol="X1")

    def test_private_bond_does_not_name_a_public_ticker(self):
        make_bond(symbol="AAPL", created_by=self.user)
        self.assertIsNone(AssetRepository().get_asset_by_symbol("AAPL"))

    def test_seed_ignores_private_bonds(self):
        private = make_bond(
            symbol="EDO0429", created_by=self.user, interest_rate=Decimal("99"), bond_type="EDO"
        )
        call_command("seed_polish_bonds", update=True, verbosity=0)
        private.refresh_from_db()
        self.assertEqual(private.interest_rate, Decimal("99"))
        self.assertTrue(Asset.objects.catalog().filter(symbol="EDO0429").exists())


class MakeManualBondsPrivateMigrationTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username="alice", password="x")
        self.bob = User.objects.create_user(username="bob", password="x")

    def hold(self, user, bond):
        Transactions.objects.create(owner=user, product=bond, quantity=1, price=100)
        UserAsset.objects.create(owner=user, ownedAsset=bond, quantity=1)

    def migrate(self):
        migration = importlib.import_module("portfolio.migrations.0009_make_manual_bonds_private")
        with self.assertLogs(migration.logger, "WARNING") as logs:
            migration.make_manual_bonds_private(apps, None)
        return logs.output

    def test_bonds_go_to_their_holders(self):
        call_command("seed_polish_bonds", verbosity=0)
        seeded = Asset.objects.get(symbol="EDO0429")
        single = make_bond(name="single")
        common = make_bond(name="common", symbol="C1", interest_rate=Decimal("5"))
        admins = make_bond(name="admins")
        unused = make_bond(name="unused")
        stock = Asset.objects.create(symbol="AAPL", name="Apple")
        LogEntry.objects.create(
            user=self.alice,
            content_type=ContentType.objects.get_for_model(Asset),
            object_id=str(admins.pk),
            action_flag=ADDITION,
        )
        for bond in (seeded, single, common, admins, stock):
            self.hold(self.alice, bond)
        self.hold(self.bob, common)

        logs = self.migrate()

        self.assertEqual(len(logs), 1)
        self.assertIn("unused", logs[0])
        for asset in (seeded, admins, unused, stock):
            asset.refresh_from_db()
            self.assertIsNone(asset.created_by, asset)
        single.refresh_from_db()
        self.assertEqual(single.created_by, self.alice)

        for user in (self.alice, self.bob):
            own = Asset.objects.get(name="common", created_by=user)
            self.assertEqual((own.symbol, own.interest_rate), ("C1", Decimal("5")))
            self.assertEqual(Transactions.objects.get(owner=user, product=own).quantity, 1)
            self.assertEqual(UserAsset.objects.get(owner=user, ownedAsset=own).quantity, 1)
        self.assertFalse(
            Transactions.objects.filter(owner=self.bob)
            .exclude(product__created_by=self.bob)
            .exists()
        )

    def test_changed_seeded_bond_is_reported(self):
        call_command("seed_polish_bonds", verbosity=0)
        Asset.objects.filter(symbol="EDO0429").update(base_interest_rate=Decimal("9"))
        logs = self.migrate()
        self.assertEqual(len(logs), 1)
        self.assertIn("EDO0429", logs[0])
