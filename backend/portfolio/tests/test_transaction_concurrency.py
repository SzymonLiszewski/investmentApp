"""
Concurrent writes to one position and concurrent snapshot rebuilds. Needs a database with row locks (PostgreSQL);
skipped on the SQLite test settings, which ignore select_for_update().
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from threading import Barrier, Event
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature

from base.models import Asset
from portfolio.models import PortfolioSnapshot, Transactions, UserAsset
from portfolio.services.portfolio_snapshots import PortfolioSnapshotService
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


@skipUnlessDBFeature("has_select_for_update")
@override_settings(USE_MOCK_DATA_FETCHER=True)
class ConcurrentRebuildTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="parallel", password="x")
        self.asset = Asset.objects.create(
            symbol="TEST.WA", name="Test", asset_type=Asset.AssetType.STOCKS
        )
        self.day = date.today() - timedelta(days=3)

    def _buy(self):
        return record_transaction(
            owner=self.user,
            product=self.asset,
            transactionType=Transactions.transaction_type.BUY,
            quantity=Decimal("1"),
            price=Decimal("10"),
            date=self.day,
            currency="PLN",
        )

    def _rebuild(self):
        PortfolioSnapshotService().build_snapshots_for_user(self.user, self.day, date.today())

    def test_older_rebuild_neither_blocks_saving_nor_overwrites_newer_result(self):
        self._buy()
        calculating, may_finish = Event(), Event()
        original = PortfolioSnapshotService._daily_snapshots

        def slow_first_rebuild(service, *args):
            snapshots = original(service, *args)
            if not calculating.is_set():
                calculating.set()
                may_finish.wait(timeout=10)
            return snapshots

        def in_thread(action):
            try:
                action()
            finally:
                connection.close()

        with (
            patch.object(PortfolioSnapshotService, "_daily_snapshots", slow_first_rebuild),
            ThreadPoolExecutor(max_workers=3) as pool,
        ):
            try:
                older = pool.submit(in_thread, self._rebuild)
                self.assertTrue(calculating.wait(timeout=10))
                # Fails with a timeout if the rebuild's lock blocks new transactions
                pool.submit(in_thread, self._buy).result(timeout=5)
                newer = pool.submit(in_thread, self._rebuild)
            finally:
                may_finish.set()
            older.result(timeout=10)
            newer.result(timeout=10)

        invested = PortfolioSnapshot.objects.values_list("total_invested", flat=True)
        self.assertEqual(list(invested), [Decimal("20")] * 4)
