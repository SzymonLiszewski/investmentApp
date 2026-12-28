"""
Concurrent writes to one position. Needs a database with row locks (PostgreSQL);
skipped on the SQLite test settings, which ignore select_for_update().
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier

from django.contrib.auth.models import User
from django.db import connection
from django.test import TransactionTestCase, skipUnlessDBFeature

from base.models import Asset
from portfolio.models import Transactions, UserAsset
from portfolio.services.transaction_service import record_transaction

PARALLEL_BUYS = 8


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentBuyTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="parallel", password="x")
        self.asset = Asset.objects.create(
            symbol="TEST.WA", name="Test", asset_type=Asset.AssetType.STOCKS
        )

    def _buy_in_parallel(self):
        start = Barrier(PARALLEL_BUYS)

        def buy(_):
            try:
                start.wait(timeout=10)
                record_transaction(
                    owner=self.user,
                    product=self.asset,
                    transactionType=Transactions.transaction_type.BUY,
                    quantity=Decimal("1"),
                    price=Decimal("10"),
                    date=date(2026, 1, 15),
                    currency="PLN",
                )
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=PARALLEL_BUYS) as pool:
            list(pool.map(buy, range(PARALLEL_BUYS)))

    def test_first_buys_create_one_position(self):
        self._buy_in_parallel()

        self.assertEqual(UserAsset.objects.get().quantity, Decimal(PARALLEL_BUYS))

    def test_buys_on_existing_position_are_not_lost(self):
        UserAsset.objects.create(
            owner=self.user,
            ownedAsset=self.asset,
            quantity=Decimal("1"),
            average_purchase_price=Decimal("10"),
            currency="PLN",
        )

        self._buy_in_parallel()

        self.assertEqual(UserAsset.objects.get().quantity, Decimal(PARALLEL_BUYS + 1))
