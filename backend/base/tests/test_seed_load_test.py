from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings

from base.models import Asset
from portfolio.models import PortfolioSnapshot, Transactions, UserAsset


@override_settings(USE_MOCK_DATA_FETCHER=True)
class SeedLoadTestTests(TestCase):
    def setUp(self):
        for symbol in ("AAA", "BBB"):
            Asset.objects.create(symbol=symbol, name=symbol)
        self.real_user = User.objects.create_user("loadtest_fan", password="x")

    def seed(self, **options):
        call_command("seed_load_test", stdout=StringIO(), **options)

    def test_every_account_gets_the_same_portfolio_and_can_log_in(self):
        self.seed(users=3)
        users = User.objects.filter(username__in=["loadtest_1", "loadtest_2", "loadtest_3"])
        self.assertEqual(users.count(), 3)
        for model, field in (
            (Transactions, "owner"),
            (UserAsset, "owner"),
            (PortfolioSnapshot, "user"),
        ):
            counts = {model.objects.filter(**{field: user}).count() for user in users}
            self.assertEqual(len(counts), 1)
            self.assertGreater(counts.pop(), 0)
        self.assertTrue(self.client.login(username="loadtest_3", password="LoadTest123!"))

    def test_reseeding_replaces_accounts_and_delete_removes_only_them(self):
        self.seed(users=3)
        self.seed(users=2)
        self.assertEqual(User.objects.count(), 3)
        self.seed(delete=True)
        self.assertEqual(list(User.objects.all()), [self.real_user])
        self.assertEqual(Transactions.objects.count(), 0)
