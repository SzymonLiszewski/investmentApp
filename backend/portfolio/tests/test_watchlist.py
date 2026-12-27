from unittest.mock import patch

from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework.test import APITestCase

from base.models import Asset
from portfolio.models import WatchlistItem


class WatchlistTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="demo", password="x")
        self.other = User.objects.create_user(username="other", password="x")
        self.tesla = Asset.objects.create(symbol="TSLA", name="Tesla")
        self.amd = Asset.objects.create(symbol="AMD", name="AMD Inc.")
        self.url = reverse("watchlist")
        self.client.force_authenticate(self.user)

    def add(self, asset):
        return self.client.post(self.url, {"asset_id": asset.id}, format="json")

    def item_url(self, asset):
        return reverse("watchlist_item", args=[asset.id])

    def test_requires_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.add(self.tesla).status_code, 401)
        self.assertEqual(self.client.delete(self.item_url(self.tesla)).status_code, 401)

    def test_added_assets_are_listed_in_order(self):
        response = self.add(self.tesla)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data, {"asset_id": self.tesla.id, "symbol": "TSLA", "name": "Tesla"}
        )
        self.add(self.amd)
        symbols = [item["symbol"] for item in self.client.get(self.url).data]
        self.assertEqual(symbols, ["TSLA", "AMD"])

    def test_adding_twice_keeps_one_item(self):
        self.add(self.tesla)
        self.assertEqual(self.add(self.tesla).status_code, 200)
        self.assertEqual(WatchlistItem.objects.count(), 1)

    def test_rejects_other_asset_types_and_unknown_ids(self):
        crypto = Asset.objects.create(
            symbol="BTC-USD", name="Bitcoin", asset_type=Asset.AssetType.CRYPTOCURRENCIES
        )
        self.assertEqual(self.add(crypto).status_code, 400)
        response = self.client.post(self.url, {"asset_id": 999999}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(WatchlistItem.objects.count(), 0)

    @patch("portfolio.services.watchlist_service.MAX_WATCHLIST_ITEMS", 1)
    def test_full_list_rejects_new_assets_only(self):
        self.add(self.tesla)
        response = self.add(self.amd)
        self.assertEqual(response.status_code, 400)
        self.assertIn("at most 1", response.data["asset_id"][0])
        self.assertEqual(self.add(self.tesla).status_code, 200)

    def test_remove(self):
        self.add(self.tesla)
        self.assertEqual(self.client.delete(self.item_url(self.tesla)).status_code, 204)
        self.assertEqual(self.client.get(self.url).data, [])
        self.assertEqual(self.client.delete(self.item_url(self.tesla)).status_code, 204)

    def test_users_have_separate_lists(self):
        WatchlistItem.objects.create(owner=self.other, asset=self.tesla)
        self.assertEqual(self.client.get(self.url).data, [])
        self.client.delete(self.item_url(self.tesla))
        self.assertTrue(WatchlistItem.objects.filter(owner=self.other).exists())
